import win32gui
import img_search_utils
import get_account

def start_game():
  handle=win32gui.FindWindow(None,"PURPLE")
  get_account.getWindow(handle) #윈도우 얻음
  success, _ =img_search_utils.searchImg('lineage_symbol.png',beforeDelay=0, afterDelay=4, _region=(0, 84, 218, 225))
  if not success:
     return
  success, _ =img_search_utils.searchImg('game_start_1.png',beforeDelay=0, afterDelay=1, _region=(0,0,1920,1080))
  if not success:
     return
  success, _ =img_search_utils.searchImg('purple_list_btn.png',beforeDelay=0, afterDelay=0, _region=(0,0,1920,1080))
  for i in range(7):
    result=img_search_utils.searchImg('game_start_2.png',beforeDelay=5, afterDelay=0, _region=(0,0,1920,1080))
    if result==0:
        break