# 유튜브 책 언급 후보 수집

매일 06:40(KST)에 새 영상의 제목과 설명란을 살펴 `data/youtube_leads.csv` 에 후보를 덧붙입니다.
책 제목 확정과 `data.csv` 반영은 사람이 합니다.

## 처음 설정

1. Google Cloud Console에서 프로젝트를 만들고 "YouTube Data API v3"를 사용 설정한 뒤 API 키를 만듭니다.
2. GitHub 저장소 Settings > Secrets and variables > Actions > New repository secret
   이름은 `YOUTUBE_API_KEY`, 값은 발급한 키입니다.
3. 이 파일들이 main 브랜치에 있어야 예약 실행이 됩니다.
4. Actions 탭 > YouTube Leads > Run workflow 에서 days를 30으로 한 번 실행합니다.

## 확인하는 법

`data/youtube_leads.csv` 를 열어 링크를 확인합니다. `상태` 칸에 승인, 보류, 제외를 적어 둡니다.
줄은 지우지 않아도 되고, 한 번 올라온 영상은 다시 올라오지 않습니다.

## 조정

- 채널 추가: `data/lead_channels.txt`
- 후보 이름 추가: `data/lead_candidates.txt`
- 찾는 말 변경: `tools/scan_youtube_leads.py` 의 `STRONG`, `WEAK`

## 한계

- 영상 속에서 말로만 나온 책은 찾지 못합니다.
- 동명이인이나 일반 단어와 같은 이름(정원, 이서, 마크 등)은 잘못 표시될 수 있습니다.
- 저장소가 공개 상태라면 후보 파일도 누구나 볼 수 있습니다.
