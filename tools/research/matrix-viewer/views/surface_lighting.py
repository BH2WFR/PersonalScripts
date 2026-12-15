"""Scene and camera lights and reflective materials for 3D views."""

import math

import numpy as np
from numpy.typing import NDArray
import pyvista as pv
from scipy.spatial.transform import Rotation
from vtkmodules.vtkCommonDataModel import vtkPolyData
from vtkmodules.vtkRenderingCore import vtkActor, vtkCamera

from ..core.data_model import SurfaceData
from ..core.render_style import FaceEdges, LightLevels, LightSource, MaterialProperties
from ..core.surface_profiles import DEFAULT_LIGHT_OFFSET

DEFAULT_MATERIAL_COLOR = "#77c892"
MODEL_RGB = "ModelRGB"
CELL_COLORS = "EntityColors"
MESH_CREASE_ANGLE = 45.0
LIGHT_MARKER_RADIUS = 0.018
LIGHT_OUTLINE_WIDTH = 2.2
LIGHT_DEPTH_STEP = 0.04

# Shade the handle in camera space, independently of the light it represents.
# The tangential change of the normal gives the inverse projected radius.
# Unlike the radial derivative, it stays smooth at the sphere's silhouette.
_MARKER_SHADER = """
    vec3 eye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0) : normalize(-vertexVC.xyz);
    vec3 n = normalize(normalVCVSOutput);
    float facing = clamp(dot(n, eye), 0.0, 1.0);
    vec3 tangent = cross(eye, n);
    float radius = length(tangent);
    tangent /= max(radius, 0.00001);
    float gradient = length(vec2(dot(dFdx(n), tangent), dot(dFdy(n), tangent)));
    float inset = (1.0 - radius) / max(gradient, 0.00001);
    vec3 key = normalize(eye + vec3(-0.42, 0.54, 0.0));
    float diffuse = max(dot(n, key), 0.0);
    float specular = pow(max(dot(n, normalize(eye + key)), 0.0), 48.0);
    vec3 body = ambientColor * (0.30 + 0.59 * diffuse + 0.06 * facing);
    body = mix(body, vec3(1.0), 0.88 * specular);
    float inner = smoothstep(outlineWidth - 0.45, outlineWidth + 0.45, inset);
    float blackWidth = 0.45 * outlineWidth;
    float white = smoothstep(blackWidth - 0.38, blackWidth + 0.38, inset);
    fragOutput0 = vec4(mix(vec3(white), body, inner), opacity);
    gl_FragDepth = inset <= outlineWidth ? 0.0 : gl_FragCoord.z;
"""


class SurfaceLighting:
    """Retain the movable light's position while using camera-relative sources."""

    def __init__(self) -> None:
        self.enabled = False
        self.source = LightSource.POINT
        self.levels = LightLevels()
        self.color: str | None = None
        self.properties = MaterialProperties()
        self.light = pv.Light(light_type="scene light", positional=True, cone_angle=180)
        self.headlight = pv.Light(light_type="headlight", positional=False)
        # Camera-light coordinates put the eye at (0, 0, 1). Raise the
        # source along view-up to separate the reflection from the view axis.
        self.camera_point = pv.Light(light_type="camera light", positional=True, cone_angle=180,
                                     position=(0.0, 0.75, 1.0), focal_point=(0.0, 0.0, 0.0))
        sphere = pv.Sphere(radius=1.0, theta_resolution=64, phi_resolution=48)
        self.marker = pv.Actor(mapper=pv.DataSetMapper(dataset=sphere))
        self.set_marker_contrast(dark_background=False)
        self.marker.prop.interpolation = "phong"
        self.marker.prop.ambient = 1.0
        self.marker.prop.diffuse = 0.0
        self.marker.prop.backface_culling = True
        self.marker.GetShaderProperty().AddFragmentShaderReplacement(
            "//VTK::Light::Impl", True, _MARKER_SHADER, False,
        )
        self.set_marker_pixel_ratio(1.0)
        self.marker.UseBoundsOff()
        self.reset()

    def set_marker_contrast(self, *, dark_background: bool) -> None:
        """Tint only the light handle. The emitted light remains neutral."""
        self.marker.prop.color = "white" if dark_background else "#ffb31a"

    def set_marker_pixel_ratio(self, ratio: float) -> None:
        """Convert the light outline width to framebuffer pixels."""
        uniforms = self.marker.GetShaderProperty().GetFragmentCustomUniforms()
        uniforms.SetUniformf("outlineWidth", LIGHT_OUTLINE_WIDTH * ratio)

    @property
    def movable(self) -> bool:
        """Whether the light handle and position gestures are active."""
        return self.enabled and self.source == LightSource.POINT

    def reset(self) -> None:
        """Restore the initial light offset, expressed in scene diagonals."""
        self.offset = np.array(DEFAULT_LIGHT_OFFSET)

    def orbit(self, dx: float, dy: float, camera_basis: NDArray[np.float64]) -> None:
        """Rotate about camera up/right, retaining the light's distance from the scene."""
        rotation = math.radians(0.6) * (dx * camera_basis[1] + dy * camera_basis[0])
        self.offset = Rotation.from_rotvec(rotation).apply(self.offset)

    def set_position(self, xyz: tuple[float, float, float], bounds: NDArray[np.float64]) -> None:
        """Place the light at XYZ in the scaled scene; keep its relative offset on resize."""
        center, diameter = self._scene_dimensions(bounds)
        offset = (np.asarray(xyz) - center) / diameter
        if not np.isfinite(offset).all() or not np.any(offset):
            raise ValueError("Choose finite XYZ coordinates away from the center of the scene.")
        self.offset = offset
        self.position(bounds)

    def translate(self, shift: NDArray[np.float64], bounds: NDArray[np.float64]) -> None:
        """Move by a world-space displacement without changing the camera."""
        _, diameter = self._scene_dimensions(bounds)
        self.offset += shift / diameter
        self.position(bounds)

    def move_in_depth(self, steps: float, camera: vtkCamera, bounds: NDArray[np.float64]) -> None:
        """Change depth along the marker's projection ray, keeping its screen center fixed."""
        direction = np.asarray(camera.GetDirectionOfProjection())
        travel = LIGHT_DEPTH_STEP * steps
        if not camera.GetParallelProjection():
            _, diameter = self._scene_dimensions(bounds)
            ray = (np.asarray(self.light.position) - camera.GetPosition()) / diameter
            depth = float(ray @ direction)
            if depth > 0:
                # Advance by the same axial depth per notch, stopping before
                # the sphere reaches the eye and its projection flips over.
                direction = ray / depth
                travel = max(travel, min(0.0, 2 * LIGHT_MARKER_RADIUS - depth))
        self.offset += travel * direction
        self.position(bounds)

    @staticmethod
    def _scene_dimensions(bounds: NDArray[np.float64]) -> tuple[NDArray[np.float64], float]:
        center = bounds.mean(axis=1)
        diameter = math.hypot(*(bounds[:, 1] - bounds[:, 0]))
        return center, diameter or 1.0

    def position(self, bounds: NDArray[np.float64] | None) -> None:
        if bounds is None or not self.movable:
            return
        center, diameter = self._scene_dimensions(bounds)
        self.light.focal_point = tuple(center)
        self.light.position = tuple(center + diameter * self.offset)
        self.marker.SetPosition(*self.light.position)
        self.marker.SetScale(diameter * LIGHT_MARKER_RADIUS)


def attach_model_colors(mesh: pv.PolyData, surface: SurfaceData) -> None:
    """Attach source colors before clipping so intersections inherit the right colors."""
    vertices = surface.colors
    fallback = pv.Color(DEFAULT_MATERIAL_COLOR).int_rgb
    if vertices is not None:
        rgb = vertices[:, :3]
        if vertices.shape[1] == 4:
            rgb = rgb.copy()
            rgb[vertices[:, 3] == 0] = fallback
        mesh.point_data[MODEL_RGB] = rgb
    lines, faces = mesh.n_lines, mesh.GetNumberOfPolys()
    if not lines and not faces and vertices is None and surface.lines is not None and surface.edge_colors is not None:
        # Hidden wires are displayed as isolated points, including wire-only CAD files.
        rgb = np.full((mesh.n_points, 3), fallback, dtype=np.uint8)
        colors = surface.edge_colors
        ids = surface.lines.reshape(-1, 3)[:, 1:]
        if colors.shape[1] == 4:
            ids, colors = ids[colors[:, 3] != 0], colors[colors[:, 3] != 0]
        rgb[ids] = colors[:, None, :3]
        mesh.point_data[MODEL_RGB] = rgb
    if not ((lines and surface.edge_colors is not None) or (faces and surface.face_colors is not None)):
        return
    # VTK orders vertices, lines and polygons in consecutive cell blocks.
    cells = np.zeros((mesh.n_cells, 4), dtype=np.uint8)
    offset = mesh.n_verts
    for count, colors in ((lines, surface.edge_colors), (faces, surface.face_colors)):
        if count and colors is not None:
            cells[offset:offset + count, 3] = 255
            cells[offset:offset + count, :colors.shape[1]] = colors
        offset += count
    mesh.cell_data[CELL_COLORS] = cells


def _material_mesh(mesh: pv.PolyData) -> pv.PolyData:
    """Prefer explicit entity colors, retaining point interpolation on other cells."""
    if CELL_COLORS not in mesh.cell_data:
        return mesh
    colors = np.asarray(mesh.cell_data[CELL_COLORS])
    missing = colors[:, 3] == 0
    if MODEL_RGB not in mesh.point_data or not missing.any():
        rgb = colors[:, :3].copy()
        rgb[missing] = pv.Color(DEFAULT_MATERIAL_COLOR).int_rgb
        mesh.cell_data[MODEL_RGB] = rgb
        return mesh
    if missing.all():
        return mesh
    # VTK maps either cell or point scalars on an actor. Split shared corners
    # only for mixed sources, after normals are computed on the connected mesh.
    groups = (mesh.GetVerts(), mesh.GetLines(), mesh.GetPolys())
    ids = np.concatenate([np.asarray(group.GetConnectivityArray()) for group in groups])
    split = pv.PolyData()
    split.points = np.asarray(mesh.points)[ids]
    start = 0
    spans = []
    for group, assign in zip(groups, (split.SetVerts, split.SetLines, split.SetPolys)):
        offsets = np.asarray(group.GetOffsetsArray())
        spans.append(np.diff(offsets))
        stop = start + group.GetNumberOfConnectivityIds()
        assign(pv.CellArray.from_arrays(offsets, np.arange(start, stop, dtype=np.int64)))
        start = stop
    for name, values in mesh.point_data.items():
        split.point_data[name] = np.asarray(values)[ids]
    if mesh.point_data.active_normals_name:
        split.point_data.active_normals_name = mesh.point_data.active_normals_name
    corners = np.repeat(colors, np.concatenate(spans), axis=0)
    assigned = corners[:, 3] != 0
    split.point_data[MODEL_RGB][assigned] = corners[assigned, :3]
    return split


def set_material_color(actor: vtkActor, color: str | None) -> None:
    """Switch between a solid override and embedded colors without recalculating normals."""
    mapper = actor.GetMapper()
    data = mapper.GetInput()
    cells = data.GetCellData().HasArray(MODEL_RGB)
    if color is None and (cells or data.GetPointData().HasArray(MODEL_RGB)):
        if cells:
            mapper.SetScalarModeToUseCellFieldData()
        else:
            mapper.SetScalarModeToUsePointFieldData()
        mapper.SelectColorArray(MODEL_RGB)
        mapper.SetColorModeToDirectScalars()
        mapper.ScalarVisibilityOn()
    else:
        mapper.ScalarVisibilityOff()
    prop = actor.GetProperty()
    prop.SetColor(*pv.Color(color or DEFAULT_MATERIAL_COLOR).float_rgb)
    prop.SetSpecularColor(1, 1, 1)


def apply_face_edges(actor: vtkActor, style: FaceEdges) -> None:
    """Use VTK's polygon mask so internal triangulation diagonals stay hidden."""
    prop = actor.GetProperty()
    prop.SetEdgeVisibility(style != FaceEdges.OFF)
    prop.SetEdgeColor(0, 0, 0)
    if style == FaceEdges.INVERTED:
        # VTK modifies diffuseColor before blending the edge into ambientColor.
        # Capture the local RGB first: scalar maps can have zero ambient light.
        actor.GetShaderProperty().AddFragmentShaderReplacement(
            "//VTK::Edges::Impl", True,
            "\nvec3 faceRGB = (ambientColor + diffuseColor) / max(ambientIntensity + diffuseIntensity, 1e-6);\n"
            "#define edgeColor (vec3(1.0) - faceRGB)\n"
            "//VTK::Edges::Impl\n#undef edgeColor\n", False,
        )


def apply_original_colors(actor: vtkActor, mesh: pv.PolyData) -> None:
    """Display the model's source bytes directly, without lighting or an override."""
    actor.GetMapper().SetInputDataObject(_material_mesh(mesh))
    set_material_color(actor, None)
    prop = actor.GetProperty()
    prop.LightingOff()
    prop.SetAmbient(1.0)
    prop.SetDiffuse(0.0)


def _mesh_with_crease_normals(mesh: pv.PolyData) -> pv.PolyData:
    """Split sharp corners on display geometry, keeping source IDs and cell colors."""
    # VTK includes line cells in point normal averaging, which can tilt even
    # planar faces along CAD boundaries. Only polygons define surface normals.
    polygons = pv.PolyData()
    polygons.SetPoints(mesh.GetPoints())
    polygons.SetPolys(mesh.GetPolys())
    polygons.GetPointData().ShallowCopy(mesh.GetPointData())
    shaded = polygons.compute_normals(cell_normals=False, split_vertices=True,
                                      feature_angle=MESH_CREASE_ANGLE)
    # Splitting appends copies of shared points. Original vertex and wire
    # indices remain valid, and the polygon order is unchanged.
    shaded.SetVerts(mesh.GetVerts())
    shaded.SetLines(mesh.GetLines())
    shaded.GetCellData().ShallowCopy(mesh.GetCellData())
    return shaded


def apply_light_levels(actor: vtkActor, levels: LightLevels) -> None:
    """Update scene illumination without modifying per-layer reflection coefficients."""
    uniforms = actor.GetShaderProperty().GetFragmentCustomUniforms()
    uniforms.SetUniformf("viewerDiffuseGain", levels.diffuse)
    uniforms.SetUniformf("viewerSpecularGain", levels.specular)
    uniforms.SetUniformf("viewerFillGain", levels.fill)
    uniforms.SetUniformf("viewerAmbientGain", levels.ambient)


def apply_material_properties(actor: vtkActor, properties: MaterialProperties) -> None:
    """Update reflection without touching the mapper, normals or source colors."""
    prop = actor.GetProperty()
    prop.SetAmbient(properties.ambient)
    prop.SetDiffuse(properties.diffuse)
    prop.SetSpecular(properties.specular)
    prop.SetSpecularPower(properties.shininess)
    actor.GetShaderProperty().GetFragmentCustomUniforms().SetUniformf("viewerFill", properties.fill)


# Both camera lights compress bright diffuse colors with one gain for all
# three channels, then blend in the highlight without clipping the hue.
_CAMERA_LIGHT_OUTPUT = (
    "  vec3 lit = diffuseColor * (direct * viewerDiffuseGain + fill * viewerFillGain);\n"
    "  float peak = max(lit.r, max(lit.g, lit.b));\n"
    "  float excess = max(peak - knee, 0.0);\n"
    "  float compressed = knee + excess / (1.0 + excess / (ceiling - knee));\n"
    "  vec3 base = max(ambientColor * viewerAmbientGain, lit * (compressed / max(peak, knee)));\n"
    "  fragOutput0 = vec4(mix(base, vec3(1.0), clamp(highlight * viewerSpecularGain, 0.0, 1.0)), opacity);\n"
)


def _camera_light_shader(source: LightSource) -> str:
    """Calculate camera lighting in view space, including two-sided PCA normals."""
    if source == LightSource.HEADLIGHT:
        # One direction across the viewport, even in perspective.
        return (
            "  float facing = clamp(abs(normalVCVSOutput.z), 0.0, 1.0);\n"
            "  float direct = facing;\n"
            "  float fill = 0.9 * viewerFill * sqrt(facing);\n"
            "  const float knee = 0.68;\n"
            "  const float ceiling = 0.93;\n"
            "  vec3 highlight = specularColor * pow(facing, specularPower) * 0.24;\n"
        ) + _CAMERA_LIGHT_OUTPUT

    # VTK transforms the single camera light on every render. Use a local
    # incident ray for each sample and a broad Blinn-Phong reflection.
    return (
        "  vec3 eye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0) : normalize(-vertexVC.xyz);\n"
        "  vec3 normal = faceforward(normalVCVSOutput, -eye, normalVCVSOutput);\n"
        "  vec3 lightDir = normalize(lightPositionVC0 - vertexVC.xyz);\n"
        "  float direct = max(dot(normal, lightDir), 0.0);\n"
        "  float fill = (1.4 - direct) * viewerFill * (0.75 + 0.25 * dot(normal, eye));\n"
        "  float alignment = clamp(dot(normal, normalize(lightDir + eye)), 0.0, 1.0);\n"
        "  vec3 highlight = direct > 0.0 ? specularColor * pow(alignment, specularPower) * 0.75 : vec3(0.0);\n"
        "  const float knee = 0.90;\n"
        "  const float ceiling = 1.0;\n"
    ) + _CAMERA_LIGHT_OUTPUT


def apply_light_source(actor: vtkActor, source: LightSource) -> None:
    """Switch lighting on an existing actor without rebuilding geometry or normals."""
    shader = actor.GetShaderProperty()
    if source != LightSource.POINT:
        shader.AddFragmentShaderReplacement("//VTK::Light::Impl", True, _camera_light_shader(source), False)
        return

    # Orient point normals toward the eye before VTK evaluates its positional
    # light. Preserve VTK's geometry-shader renaming when face edges are on.
    mesh = actor.GetMapper().GetInput()
    orient = ""
    if isinstance(mesh, vtkPolyData) and not mesh.GetNumberOfPolys() and mesh.GetNumberOfPoints() >= 3:
        orient = ("  vec3 towardEye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0) : -vertexVC.xyz;\n"
                  "  if (dot(normalVCVSOutput, towardEye) < 0.0) normalVCVSOutput = -normalVCVSOutput;\n")
    shader.AddFragmentShaderReplacement(
        "//VTK::Light::Impl", True, orient +
        "  vec3 fillEye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0) : normalize(-vertexVC.xyz);\n"
        "  float fillWeight = viewerFill * (0.5 + 0.5 * abs(dot(normalVCVSOutput, fillEye)));\n"
        "//VTK::Light::Impl", False,
    )
    # Split the old mix into the incident term and its missing-light complement.
    # Changing either gain leaves the other term and the highlight untouched.
    shader.AddFragmentShaderReplacement(
        "ambientColor + diffuse + specular", False,
        "mix(max(ambientColor * viewerAmbientGain, diffuse * viewerDiffuseGain + "
        "(diffuseColor - diffuse) * fillWeight * viewerFillGain), "
        "vec3(1.0), clamp(specular * viewerSpecularGain, 0.0, 1.0))", False,
    )


def apply_glossy_material(actor: vtkActor, mesh: pv.PolyData, color: str | None,
                          *, properties: MaterialProperties = MaterialProperties(), preserve_creases: bool = True,
                          use_color_map: bool = False, source: LightSource = LightSource.POINT,
                          levels: LightLevels = LightLevels()) -> None:
    """Light polygons or local XYZ tangent planes, optionally retaining the mapper's scalar colors."""
    mapper = actor.GetMapper()
    # Keep normals on the mapper's concrete geometry. The scalar-selection
    # pipeline created by add_mesh can otherwise replace its output on render.
    prop = actor.GetProperty()
    prop.LightingOn()
    prop.SetInterpolationToPhong()
    normals = None
    if mesh.GetNumberOfPolys():
        if preserve_creases:
            mesh = _mesh_with_crease_normals(mesh)
        elif mesh.GetPointData().GetNormals() is None:
            normals = mesh.compute_normals(cell_normals=False, split_vertices=False).GetPointData().GetNormals()
    elif mesh.GetNumberOfLines():
        # Curve segments have no surface normal.
        prop.LightingOff()
    elif mesh.n_points >= 3:
        if mesh.GetPointData().GetNormals() is None:
            from vtkmodules.vtkFiltersPoints import vtkPCANormalEstimation

            pca = vtkPCANormalEstimation()
            pca.SetInputData(mesh)
            pca.SetSampleSize(min(20, mesh.n_points))
            # Isolated samples have a tangent plane but no intrinsic front face.
            pca.SetNormalOrientationToAsComputed()
            pca.Update()
            normals = pca.GetOutput().GetPointData().GetNormals()
    else:
        prop.SetRenderPointsAsSpheres(True)
    if normals is not None:
        mesh.GetPointData().SetNormals(normals)
    if use_color_map:
        # Keep the selected point field, lookup table and legend bound by add_mesh.
        mapper.SetInputDataObject(mesh)
        prop.SetSpecularColor(1, 1, 1)
    else:
        mapper.SetInputDataObject(_material_mesh(mesh))
        set_material_color(actor, color)
    if prop.GetLighting():
        apply_material_properties(actor, properties)
        apply_light_levels(actor, levels)
        apply_light_source(actor, source)
