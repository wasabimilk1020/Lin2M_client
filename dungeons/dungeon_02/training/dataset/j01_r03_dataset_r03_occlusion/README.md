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

# R03 occlusion supplement (2026-12-25)

Latest debug run: 20261225_220445_782749, segment r02_r03.
Frames 49–51 detected at 0.899, 0.925, 0.891. Frame 52 missed.
Frame 53 detected at 0.434. Frames 54–56 missed consecutively and the route stopped.
Included original frames 52–56, class 1 only. Bounding boxes follow the original
triangle extent, estimated from frame 51 using the registered floor-border offsets,
then visually reviewed. Characters and enemies partly obscure the triangle.
They are not new object classes. Original JPG bytes are unchanged.

All original 86 training and 20 validation images and labels are preserved.
Five new frames are added to training (91 total). Validation is unchanged,
because adjacent frames from this same failure run are not independent.
A fresh gameplay recording is needed for independent occlusion validation.
Do not train on the new frames alone; the other four classes must be retained.

Extract the folder under dungeons/dungeon_02/training/dataset/.
From the repository root, fine-tune the existing model under a new run name:

python -m dungeons.dungeon_02.training.train_j01_r03 --device 0 --epochs 100 --batch 8 --dataset dungeons/dungeon_02/training/dataset/j01_r03_dataset_r03_occlusion --base dungeons/dungeon_02/models/runs/j01_r03/weights/best.pt --name j01_r03_r03_occlusion

Test with the new weights without replacing the deployed model:

python -m dungeons.dungeon_02.navigation.r01_j01 --target R03 --extension-weights dungeons/dungeon_02/models/runs/j01_r03_r03_occlusion/weights/best.pt
