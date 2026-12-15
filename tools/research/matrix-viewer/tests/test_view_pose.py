"""Full-precision view transfer and camera conventions."""

from dataclasses import replace
from importlib import import_module
import json
import unittest

import numpy as np

from test_data_model import PACKAGE  # Register the private package.

pose = import_module("personal_matrix_viewer.core.view_pose")


class ViewPoseTests(unittest.TestCase):
    def test_plot_transfer(self) -> None:
        source = pose.Reference.from_bounds(((0., 100.), (-10., 10.)))
        target = pose.Reference.from_bounds(((100., 300.), (0., 5.)))
        ranges = ((12., 62.), (-6., -1.))
        view = pose.ViewPose.from_plot(source, ranges)
        self.assertEqual(view.zoom, (2., 4.))
        self.assertEqual(pose.ViewPose.parse(view.text()), view)
        self.assertEqual(view.transfer(target, relative=False).ranges(), ranges)
        scaled = view.transfer(target, relative=True)
        self.assertEqual(scaled.zoom, view.zoom)
        self.assertEqual(scaled.ranges(), ((124., 224.), (1., 2.25)))

    def test_camera_axes_and_poles(self) -> None:
        target = (2., 4., 7.)
        for elevation in (-90., -52., 0., 32., 90.):
            for roll in (-45., 0., 89., 180.):
                cam = pose.CameraAngles(125., elevation, roll, 30., False)
                eye, up = cam.vectors(target)
                rebuilt = pose.CameraAngles.from_eye(target, eye, False, up=up)
                np.testing.assert_allclose(rebuilt.vectors(target), (eye, up), atol=1e-12)
        straight = pose.CameraAngles.from_eye(target, (2., 5., 7.), True)
        np.testing.assert_allclose((straight.azimuth, straight.elevation, straight.distance), (90., 0., 1.))

    def test_camera_transfer(self) -> None:
        source = pose.Reference.from_bounds(((0., 3.), (0., 4.), (4., 4.)))
        target = pose.Reference.from_bounds(((-3., 3.), (-4., 4.), (0., 0.)))
        for parallel in (True, False):
            cam = pose.CameraAngles(-30., 25., 18., 12., parallel)
            view = pose.ViewPose(source, (1., 2., 5.), (2.5,), cam)
            self.assertEqual(pose.ViewPose.parse(view.text()), view)
            absolute = view.transfer(target, relative=False)
            self.assertEqual(absolute.center, view.center)
            self.assertEqual(absolute.camera, cam)
            self.assertEqual(absolute.spans, (2.,))
            scaled = view.transfer(target, relative=True)
            self.assertEqual(scaled.center, (-1., 0., 2.))
            self.assertEqual(scaled.spans, (4.,))
            self.assertEqual(scaled.camera, replace(cam, distance=24.))

    def test_reject_invalid_input(self) -> None:
        source = pose.Reference.from_bounds(((0., 3.), (0., 4.), (4., 4.)))
        cam = pose.CameraAngles(0., 85., 31., 1., False)
        view = pose.ViewPose(source, (0., 0., 0.), (3.,), cam)
        with self.assertRaises(ValueError):
            view.transfer(pose.Reference.from_bounds(((1., 3.), (2., 3.))), relative=True)
        data = json.loads(view.text())
        for patch in (dict(zoom=[0]), dict(zoom=[True]), dict(zoom=[float("nan")]), dict(center=[0, 1]),
                      dict(camera=None), dict(reference={}), dict(camera={**data["camera"], "distance": -1}),
                      dict(camera={**data["camera"], "elevation": 91}), dict(camera={**data["camera"], "parallel": 1})):
            with self.assertRaises(ValueError):
                pose.ViewPose.parse(json.dumps({**data, **patch}))
        for text in ("", "{}", "[1.0]", "invalid", "[" * 2000):
            with self.assertRaises(ValueError):
                pose.ViewPose.parse(text)
