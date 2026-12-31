# 클라이언트 AI 에이전트용 로그

`client.py` 실행 시 일반 로그와 구조화 이벤트를 단일 `logs/client.jsonl`에 기록한다.
UTF-8 JSON 객체를 한 줄에 하나씩 기록하며, 기존과 동일하게 자정에 회전하고 이전 파일은 최대 7개 보관한다.
기존 `logs/client.log` 및 `logs/agent.jsonl`은 더 이상 작성하지 않는다.
과거 파일은 임의로 삭제하거나 변환하지 않는다. 던전별 `debug/.../result.jsonl`은 기존대로 유지한다.
새 로그는 별도 서버 전송을 하지 않는다.

## 실행 연결

- `computer_id`: 클라이언트 설정에 있는 컴퓨터 ID (설정 로드 전에는 null).
- `session_id`: 클라이언트 프로세스마다 새로 생성되는 ID.
- `run_id`: 캐릭터별 루틴 실행 번호. 프로세스를 재시작하면 1부터 시작한다.
- `character_name`, `handle`, `routine`: 어떤 캐릭터의 어떤 버튼 실행인지 나타낸다.
- `step`, `event`, `result`: 처리 단계, 이벤트, 결과 코드.
- `scope`: 중첩된 trace_step 함수 이름의 목록.
- `details`: 탐지 조건, 점수, 픽셀 수, 실패 이유, 소요 시간 등 이벤트별 실제 값.
- `traceback`: 예외가 기록된 경우에만 포함된다.
- `time`은 시간대 오프셋을 포함한다. `schema_version`은 현재 1이다.

여러 PC의 로그를 함께 수집할 때 같은 실행은 `(session_id, run_id)`로 묶는다.
큐·접속·초기화 단계처럼 캐릭터별 실행이 시작되기 전에는 run_id가 null일 수 있다.
이전 녹화가 늦게 정리되는 경우 해당 녹화의 run_id로 로그를 남긴다.

## 에이전트가 볼 순서

1. `step=mainLoop, event=RUN_END`의 result와 details.phase, details.message를 확인한다.
   SUCCESS, SKIPPED는 실패가 아니다. INVALID_WINDOW, WINDOW_ACTIVATION_FAILED,
   WAKE_FAILED, INVALID_DATA, ROUTINE_FAILED, SLEEP_FAILED, EXCEPTION은 기존 결과 코드다.
   BATCH_END의 COMPLETED는 큐 작업이 끝났다는 의미이며 모든 캐릭터가 성공했다는 뜻은 아니다.
2. 같은 실행에서 직전 trace_step END와 이미지/HSV/밝기/시리얼 로그를 확인한다.
   NOT_FOUND, NO_MATCH, 하위 함수 FAILED는 선택적인 이미지 미검출일 수 있으므로
   단독으로 전체 루틴 실패로 판단하지 않는다. ACK는 하드웨어 명령 완료이지 게임 상태 확인이 아니다.
3. `navigation/DEBUG_CREATED`의 details.result_file에서 던전 상세 로그를 읽는다.
   CAPTURE_BACKEND, WAYPOINT_READY, ROUTE_END 요약도 client.jsonl에 기록한다.
   YOLO 프레임별 좌표·영상·모델 추론 시간은 기존 상세 로그에만 기록한다.
   route_complete는 기존 루틴 성공 기준이며 미검증 경유지의 실제 도착까지 보장하지 않는다.
4. `capture_failure/END/SAVED` 및 `recording/END/SAVED` 또는 PARTIAL_SAVED의
   details.path로 실패 당시 스크린샷 및 녹화를 찾는다.
   녹화가 없는 경우 SKIPPED, FILE_MISSING_OR_EMPTY, FAILED 등을 확인한다.

기존 화면 캡처 횟수, 입력 명령, 탐지 임계값, 재시도 정책, 실패 반환값,
서버 execution_result와 logEvent 형식은 변경하지 않았다.
JSONL에 캐릭터 이름, 실행 좌표, OCR 인식 결과, 로컬 파일 경로 등이 포함되므로
외부로 전송하는 에이전트를 붙일 때는 필요한 범위만 전달한다.
