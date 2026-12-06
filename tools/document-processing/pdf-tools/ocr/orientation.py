"""Choose the reading direction of rectified RapidOCR lines in rendered-page coordinates."""

import math
from typing import Any, cast

import cv2
import numpy as np
from rapidocr import RapidOCR
from rapidocr.ch_ppocr_rec.typings import TextRecOutput, WordInfo

from .model import AngleMode


LIMIT_DEGREES = 100


class OrientedRapidOCR(RapidOCR):
    """Keep each detected quadrilateral in the reading order of its recognition crop."""

    def __init__(self, params: dict[str, Any], mode: AngleMode) -> None:
        super().__init__(params=params)
        self.mode = mode

    def crop_text_regions(self, img: np.ndarray, det_boxes: np.ndarray) -> list[np.ndarray]:
        """Rectify detected lines and resolve the two possible directions along each line."""
        crops = super().crop_text_regions(img, det_boxes)
        ambiguous: list[int] = []
        for i, box in enumerate(det_boxes):
            # RapidOCR turns tall crops 90° counterclockwise after its perspective warp.
            # Match its integer crop dimensions, including the 1.5 aspect-ratio cutoff.
            edges = np.linalg.norm(np.roll(box, -1, axis=0) - box, axis=1)
            if int(max(edges[1], edges[3])) >= 1.5 * int(max(edges[0], edges[2])):
                box[:] = np.roll(box, -1, axis=0)
            if self.mode == "limited":
                dx, dy = (box[1] - box[0]) + (box[2] - box[3])
                angle = abs(math.degrees(math.atan2(dy, dx)))
                if angle > LIMIT_DEGREES:
                    crops[i] = cv2.rotate(crops[i], cv2.ROTATE_180)
                    box[:] = np.roll(box, 2, axis=0)
                elif 180 - angle <= LIMIT_DEGREES:
                    ambiguous.append(i)
            elif self.mode == "full":
                ambiguous.append(i)

        if ambiguous:
            oriented, classification = self.cls_and_rotate([crops[i] for i in ambiguous])
            assert classification.cls_res is not None
            for i, crop, (label, score) in zip(ambiguous, oriented, classification.cls_res, strict=True):
                crops[i] = crop
                if label == "180" and score > self.cfg.Cls.cls_thresh:
                    det_boxes[i] = np.roll(det_boxes[i], 2, axis=0)
        return crops

    def calc_word_boxes(self, img: list[np.ndarray], dt_boxes: np.ndarray,
                        rec_res: TextRecOutput) -> tuple[tuple[tuple[str, float, np.ndarray], ...], ...]:
        """Project recognition-space word corners back to the page in their reading order."""
        assert rec_res.txts is not None
        lines = []
        for crop, box, text, score, info in zip(img, dt_boxes, rec_res.txts, rec_res.scores,
                                                rec_res.word_results, strict=True):
            h, w = crop.shape[:2]
            rect = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
            words, quads, scores = self.cal_rec_boxes.cal_ocr_word_box(
                text, rect, cast(WordInfo, info), self.return_single_char_box)
            if not quads:
                lines.append(((text, score, box),))
                continue
            quads = self.cal_rec_boxes.adjust_box_overlap(quads)
            transform = cv2.getPerspectiveTransform(rect, box.astype(np.float32))
            points = np.asarray(quads, dtype=np.float32).reshape(-1, 1, 2)
            mapped = cv2.perspectiveTransform(points, transform).reshape(-1, 4, 2)
            lines.append(tuple(zip(words, scores, mapped)))
        return tuple(lines)
