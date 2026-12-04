"""Keep frame evidence for readable plates whose vehicle wasn't tracked."""

from collections import defaultdict
import re

from src.core.ocr.postprocessor import PlatePostprocessor


class UnassignedPlates:
    VIRTUAL_VEHICLE_TYPE = "Xe máy (Ước lượng)"
    UNKNOWN_VEHICLE_TYPE = "Phương tiện (Ước lượng)"

    @classmethod
    def _vehicle_type_for_plate(cls, number):
        if re.match(r"^[0-9]{2}-(?:[A-Z][0-9]|MD[0-9]) ", number):
            return cls.VIRTUAL_VEHICLE_TYPE
        return cls.UNKNOWN_VEHICLE_TYPE

    def __init__(self):
        self.sightings = defaultdict(list)
        self.last_seen = float("-inf")

    def observe(self, second, frame, plates, detector, ocr):
        for plate in plates:
            crop = detector.crop_plate(frame, plate["original_bbox"])
            if crop is None or not crop.size or ocr is None:
                continue
            read = ocr.recognize_local_yolo(crop)
            confidence = float(read.get("avg_conf", 0))
            if confidence < 0.70:
                continue
            number = PlatePostprocessor.format_vietnamese_plate(
                read.get("raw_text", ""), read.get("plate_type"),
                read.get("text_lines"), confidence)
            if PlatePostprocessor.validate_plate(number):
                self.sightings[number].append((second, plate["bbox"], confidence))
                self.last_seen = second

    def add_confirmed(self, tracks, frames, sample_period, box_iou):
        frame_at = {frame["time"]: frame for frame in frames}
        next_id = max((track["track_id"] for track in tracks), default=0) + 1
        for number, readings in self.sightings.items():
            # Agree on both text and position across distinct sampled frames.
            # A single OCR result, or two boxes in one frame, cannot confirm a plate.
            sequences = []
            for reading in readings:
                second, bbox, _ = reading
                matches = [(box_iou(seq[-1][1], bbox), i) for i, seq in enumerate(sequences)
                           if 0 < second - seq[-1][0] <= 2 * sample_period + 0.002]
                overlap, index = max(matches, default=(0, 0))
                if overlap >= 0.30:
                    sequences[index].append(reading)
                else:
                    sequences.append([reading])
            for seq in sequences:
                if len(seq) < 2:
                    continue
                # A plate may fall just outside the tracked vehicle box and be
                # read again as an unmatched plate. Keep its real vehicle row.
                duplicate_of_vehicle = False
                for track in tracks:
                    if track.get("virtual") or PlatePostprocessor.clean_text(track.get("plate_number") or "") != PlatePostprocessor.clean_text(number):
                        continue
                    matches = 0
                    for second, bbox, _ in seq:
                        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
                        for vehicle in frame_at[second]["vehicles"]:
                            if vehicle["track_id"] != track["track_id"]:
                                continue
                            x1, y1, x2, y2 = vehicle["bbox"]
                            margin = (x2 - x1) * 0.10
                            if x1 - margin <= cx <= x2 + margin and y1 + (y2 - y1) * 0.4 <= cy <= y2:
                                matches += 1
                                break
                    if matches >= 2:
                        duplicate_of_vehicle = True
                        break
                if duplicate_of_vehicle:
                    continue
                vehicle_type = self._vehicle_type_for_plate(number)
                tracks.append({
                    "track_id": next_id, "vehicle_type": vehicle_type,
                    "virtual": True, "first_seen": seq[0][0],
                    "last_seen": seq[-1][0], "plate_number": number,
                    "plate_confidence": round(max(read[2] for read in seq), 3),
                    "plate_observations": len(seq), "plate_candidates": [number], "plate_status": "confirmed",
                })
                for second, bbox, _ in seq:
                    frame_at[second]["vehicles"].append({
                        "track_id": next_id, "vehicle_type": vehicle_type,
                        "bbox": bbox,
                    })
                next_id += 1
