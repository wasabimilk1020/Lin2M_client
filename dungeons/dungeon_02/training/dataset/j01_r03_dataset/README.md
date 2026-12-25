# dungeon_02 J01–R03 training dataset

Extract this folder under dungeons/dungeon_02/training/dataset/.
Train from repository root:
  python -m dungeons.dungeon_02.training.train_j01_r03 --device 0 --epochs 100 --batch 8

Training: 86 images (including 5 synthetic top-edge crops); validation: 20 images.
Source: symbol_1.mp4–symbol_4.mp4. Labels are manual bounding boxes of visible portions.
Class 0: diamond ornament; class 1: left corner triangle, not opposite mirrored corner;
class 2: large ornament; class 3: pillar body; class 4: pillar ground footprint.
Existing R01–J01 landmark model is separate and unchanged.
Validation is from the same source recordings: real gameplay performance must be tested.
