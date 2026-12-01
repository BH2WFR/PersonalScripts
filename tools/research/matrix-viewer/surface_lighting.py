"""Scene-relative movable light and reflective materials for the 3D viewer."""

import math

import numpy as np
from numpy.typing import NDArray
import pyvista as pv
from scipy.spatial.transform import Rotation
from vtkmodules.vtkRenderingCore import vtkActor


DEFAULT_MATERIAL_COLOR = "#77c892"
DEFAULT_LIGHT_DIRECTION = (0.8, 0.25, 1.2)


class SurfaceLighting:
    """Orbit one positional light around the displayed geometry in world coordinates."""

    def __init__(self) -> None:
        self.enabled = False
        self.color = DEFAULT_MATERIAL_COLOR
        self.light = pv.Light(light_type="scene light", positional=True, cone_angle=180)
        self.marker = pv.Actor(mapper=pv.DataSetMapper(dataset=pv.Sphere(radius=1.0)))
        self.marker.prop.color = "red"
        self.marker.prop.lighting = False
        self.marker.UseBoundsOff()
        self.reset()

    def reset(self) -> None:
        """Restore the initial light offset, expressed in scene diagonals."""
        self.offset = 0.52 * np.asarray(DEFAULT_LIGHT_DIRECTION) / np.linalg.norm(DEFAULT_LIGHT_DIRECTION)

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

    def move_in_depth(self, steps: float, toward_camera: NDArray[np.float64], bounds: NDArray[np.float64]) -> None:
        """Move away from the camera on wheel-up by four percent of the model diagonal per notch."""
        self.offset -= 0.04 * steps * toward_camera
        self.position(bounds)

    @staticmethod
    def _scene_dimensions(bounds: NDArray[np.float64]) -> tuple[NDArray[np.float64], float]:
        center = bounds.mean(axis=1)
        diameter = math.hypot(*(bounds[:, 1] - bounds[:, 0]))
        return center, diameter or 1.0

    def position(self, bounds: NDArray[np.float64] | None) -> None:
        if bounds is None or not self.enabled:
            return
        center, diameter = self._scene_dimensions(bounds)
        self.light.focal_point = tuple(center)
        self.light.position = tuple(center + diameter * self.offset)
        self.marker.SetPosition(*self.light.position)
        self.marker.SetScale(diameter * 0.018)


def apply_glossy_material(actor: vtkActor, mesh: pv.PolyData, color: str) -> None:
    """Light actual polygon normals or local tangent planes of unconnected XYZ samples."""
    mapper = actor.GetMapper()
    # Keep normals on the mapper's concrete geometry. The scalar-selection
    # pipeline created by add_mesh can otherwise replace its output on render.
    mapper.SetInputDataObject(mesh)
    mapper.ScalarVisibilityOff()
    prop = actor.GetProperty()
    prop.SetColor(*pv.Color(color).float_rgb)
    prop.LightingOn()
    prop.SetInterpolationToPhong()
    prop.SetAmbient(0.22)
    prop.SetDiffuse(0.78)
    prop.SetSpecular(0.55)
    prop.SetSpecularColor(1, 1, 1)
    prop.SetSpecularPower(32)
    if mesh.GetNumberOfPolys():
        normals = mesh.compute_normals(cell_normals=False, split_vertices=False).GetPointData().GetNormals()
    elif mesh.GetNumberOfLines():
        # Curve segments have no surface normal.
        prop.LightingOff()
        return
    elif mesh.n_points >= 3:
        from vtkmodules.vtkFiltersPoints import vtkPCANormalEstimation

        pca = vtkPCANormalEstimation()
        pca.SetInputData(mesh)
        pca.SetSampleSize(min(20, mesh.n_points))
        # Isolated samples have a tangent plane but no intrinsic front face.
        pca.SetNormalOrientationToAsComputed()
        pca.Update()
        normals = pca.GetOutput().GetPointData().GetNormals()
        # Orient the transformed normal toward the eye before VTK evaluates
        # its positional light. Camera and axis changes then need no new PCA.
        actor.GetShaderProperty().AddFragmentShaderReplacement(
            "//VTK::Normal::Impl", True,
            "//VTK::Normal::Impl\n"
            "  vec3 towardEye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0) : -vertexVC.xyz;\n"
            "  if (dot(normalVCVSOutput, towardEye) < 0.0) normalVCVSOutput = -normalVCVSOutput;\n",
            False,
        )
    else:
        prop.SetRenderPointsAsSpheres(True)
        return
    mesh.GetPointData().SetNormals(normals)
