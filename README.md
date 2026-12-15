# 상권레이더 Pro — Vercel 영구 무료 배포 가이드 (명령어 입력 없음)

1. 이 압축 파일(`sbiz_competitor_vercel.zip`)을 바탕화면 등에 압축 해제합니다.
2. GitHub(https://github.com)에 무료 가입/로그인 후 오른쪽 위 `+` -> `New repository`를 누릅니다.
3. 저장소 이름(예: `sbiz-radar`)을 적고 `Create repository`를 누릅니다.
4. 화면 중간의 `uploading an existing file` 글자를 누른 뒤, 압축 푼 폴더 안의 파일/폴더(`api`, `public`, `requirements.txt`, `vercel.json`)를 마우스로 통째로 끌어다 놓고 초록색 `Commit changes` 버튼을 누릅니다.
5. Vercel(https://vercel.com)에 들어가서 `Continue with GitHub`로 무료 가입합니다(카드 등록 불필요).
6. `Add New...` -> `Project` -> 방금 만든 `sbiz-radar` 옆의 `Import`를 누릅니다.
7. `Environment Variables`를 펼쳐서 아래를 추가합니다:
   - Name: `DATA_GO_KR_KEY`
   - Value: 공공데이터포털에서 발급받은 인증키 붙여넣기
   - `Add` 클릭
8. 아래 `Deploy` 버튼을 누르고 1분 정도 기다리면 나만의 무료 웹사이트 주소가 완성됩니다!
