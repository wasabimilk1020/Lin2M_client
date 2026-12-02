import img_search_utils
import time
from log_context import trace_step, log_event

x, y, width, height = 760, 640, 400, 100
match_list = ["auto_hunting.png", "auto_organize.png", "auto_schedule.png"]

@trace_step
def checkHunting():
  for i in range(5):
    success, match_data = img_search_utils.img_matchTemplate(
      match_list, x, y, width, height
    )

    if success:
      title, _, _ = match_data
      log_event("checkHunting", "STATE", "FOUND", image=title, checks=i + 1)
      return True, title.replace(".png", "")

    if i < 4:
      time.sleep(0.3)

  log_event("checkHunting", "STATE", "NOT_FOUND", checks=5)
  return False, "사냥 멈춰있음"
