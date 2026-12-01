# Photoshop ↔ Aseprite 개발 현황

확인일 2026-12-01 · 기본 브랜치 `main` · [개발 브랜치](https://github.com/rodetoast/PS2ASE/tree/codex/photoshop-2027-candidate-20261124) · [RC3 제품 소스 커밋](https://github.com/rodetoast/PS2ASE/commit/ac0d5d96c4f33859f18e191e3eef63cc280fd1f2)

아티스트가 Photoshop과 Aseprite 사이에서 레이어와 프레임을 주고받습니다.

- 현재 Rod 표시명 **Photoshop ↔ Aseprite** · Toast9에 남은 기존 표시명 **Ase-PS Bridge Pro** · 런처 app_id `ps2ase`
- 기술 구성 Python, PySide6, Windows pywin32/Photoshop JSX, PyInstaller
- 구현 기능 로컬 파일을 통한 레이어 전송과 프레임·정렬 지원

## 배포 상태

**0.3.7** · `0.3.7-rc3-ac0d5d9` · `ps2ase--0.3.7-rc3-ac0d5d9.zip` (onefile) · 실행 파일 `bridge_ui.exe`. [Rod 운영 카탈로그17](https://github.com/rodetoast/creative-group-releases/releases/tag/rodetoast-catalog-000017)

검증한 원본 RC3가 정식 운영 바이트입니다. ZIP 59,384,136 bytes, SHA-256 `1fb75f6656c44b2f92106e97f3f30ce420248456a18e5168c865dab8122c851b`. 기존 Toast9 카탈로그의 PS2ASE는 0.3.6이며 Bridge가 Rod17을 조회할 수 있습니다. 제품 저장소의 RC3 Release는 기존 시험용 Pre-release입니다. [공개 자산 및 호환 검증](https://github.com/rodetoast/creative-group-launcher/blob/codex/workspace-refinement-20261125/docs/PS2ASE_0.3.7_LAUNCHER_ACCEPTANCE.ko.md#rod17-운영-배포-2026-12-01)

## 런처 사전 배포 검증 (2026-12-01)

[RC3 런처 검증 결과](https://github.com/rodetoast/creative-group-launcher/blob/2a98b9cabb4a8d35d2f11bc4445af45ab72464fd/docs/PS2ASE_0.3.7_LAUNCHER_ACCEPTANCE.ko.md). Rod 및 격리 Toast Bridge에서 0.3.6 → 0.3.7, 새 설치, 실행 중 차단, 실패 복구 및 같은 RC3 재설치를 확인했습니다. 기존 링크는 보존됩니다. 이름 변경 후 사용자가 명시적으로 다시 만들면 링크가 하나 더 생깁니다. 격리 Windows 결과를 정식 Rod17 게시 근거로 재사용했습니다. 직원 PC 적용 및 게시 후 호스트 기능 시험은 미확인입니다.

## 개발과 검증

Aseprite 스크립트·단축키는 시작 시 변경하지 않습니다. 설치·갱신은 사용자가 동의하고 Aseprite가 종료된 경우에만 진행합니다.

**RC2 Windows 후보** `0.3.7-rc2-eadff73`를 로컬에 제작했습니다. 최종 소스 전체 자동 테스트 158개, Windows x64 Onefile의 아카이브·리소스·ZIP 해시 및 격리된 offscreen 시작을 확인했습니다. [런처 인계와 테스트 PC 절차](RELEASE_0.3.7_HANDOFF.md#rc2-2026-11-27), [릴리스 노트](../RELEASE_v0.3.7.md).

2026-12-01에 기존 파일을 재빌드 없이 [테스트 전용 Pre-release](https://github.com/rodetoast/PS2ASE/releases/tag/v0.3.7-rc2-eadff73)로 공유했습니다. 공개 다운로드의 ZIP·체크섬 크기와 SHA-256이 원본과 일치했고, Latest는 변경되지 않았습니다.

**RC3 Windows 후보** `0.3.7-rc3-ac0d5d9`를 제작했습니다. 한·영·일 실습 안내 문구만 바꿨습니다. 가이드 39개 및 EXE 내장 리소스를 사용한 Aseprite 배치 5개 통과. 실제 RC3 EXE의 Photoshop 2027 Normal 양방향과 내장 PSD 네 레이어 실습, 실습의 Windows 클립보드 격리를 확인했습니다. [RC3 해시, 검증 범위 및 공유 인계](RELEASE_0.3.7_HANDOFF.md#rc3-2026-12-01).

**RC3 테스트 공유** 기존 패키지를 재빌드하지 않고 [테스트 전용 Pre-release](https://github.com/rodetoast/PS2ASE/releases/tag/v0.3.7-rc3-ac0d5d9)로 게시했습니다. [ZIP](https://github.com/rodetoast/PS2ASE/releases/download/v0.3.7-rc3-ac0d5d9/ps2ase--0.3.7-rc3-ac0d5d9.zip)과 [SHA256SUMS.txt](https://github.com/rodetoast/PS2ASE/releases/download/v0.3.7-rc3-ac0d5d9/SHA256SUMS.txt)의 공개 재다운로드 크기·SHA-256이 원본과 일치했습니다. Latest, 운영 0.3.6과 RC1·RC2는 변경하지 않았습니다.

**독립 검증 완료** [최종 RC3 독립 Windows 검증](https://github.com/rodetoast/southpaw-development-hub/issues/3#issuecomment-7300983306)에서 공개 패키지 해시, RC2 설정 사본을 사용한 시작, Lua·키맵 보존 및 실제 연습 문서 열기 안내가 통과했습니다. 기존 RC2 설치·Trust 및 개발 PC의 RC3 Photoshop 2027 양방향·PSD 실습 결과를 재사용했습니다. 물리 단축키와 Photoshop 2026 이하 실기동은 반복하지 않았습니다. 중앙 이슈 #1~#3은 모두 닫혔습니다.

**런처 인계** [0.3.6 → 0.3.7 수락 시험](RELEASE_0.3.7_HANDOFF.md#launcher-acceptance-036-to-037)과 위 결과를 참조하세요. Rod17 공개 이후에도 기존 방식을 사용해 런처에서 설치·업데이트할 수 있습니다.

## 패키징과 다음 단계

### 제품 표시명 및 UI 후속 변경

- 초기 설정 마무리: 경고 유지/끄기 설명을 실제 Photoshop 호출 방향에 맞췄습니다. 테스트 PNG 열기는 Aseprite 상태에 맞춰 제공하고, 완료 카드의 여백과 단계 이동 시 임시 파일 정리를 개선했습니다. 같은 세션의 확인 결과는 보존합니다. [변경 화면 및 실사용 체크리스트](ui-reviews/setup-practical-check/README.md). 물리 키와 Trust 실조작은 다음 수동 검증 범위입니다.

- 초기 설정 가이드를 비모달로 구성하고, 스크롤 밖의 단계별 조작과 마무리 점검표를 추가했습니다. 경고 파일 설정과 적용 확인을 분리하며, Aseprite는 테스트 PNG의 새 복사 결과(F5 경로)와 F4 사용자 확인을 구분합니다. Windows Qt·Aseprite CLI 검증 내용 및 [네 단계 실제 화면](ui-reviews/setup-workflow/README.md). 물리 키 입력은 미검증이며, 운영 버전과 기존 후보 패키지는 그대로입니다.

- 초기 설정 가이드가 Photoshop 제품명·내부 버전·빌드·경로·실행 상태와 경고 설정을 분리해 보여줍니다. Windows EXE 아이콘을 사용하고 설치, Trust 및 단축키 확인은 별개로 표시합니다. [Windows Qt 실제 구현 화면](ui-reviews/setup-cards/README.md). 기존 안전 조건과 운영·후보 패키지는 변경하지 않았습니다.

- 미리보기를 창 높이에 맞추고 원본에서 최근접 리샘플링합니다. 좁은 창에서 양방향 전송 버튼을 먼저 노출하고, 환경 설정의 설치·키 등록·Trust·실동작 확인을 분리했습니다. SVG와 시각 도움말 6종, 실행 경고 안내도 다듬었습니다. [Windows Qt 검토 및 합본](ui-reviews/ui-refinement/README.md). 새 패키지와 운영 변경은 없습니다.

- 런처 0.2.2 구현의 Pretendard Variable(OFL)과 다크/보라색 토큰을 Widgets에 적용했습니다. 편집 도구는 SVG와 두 줄 배치를 유지하고, 정렬/프레임 모드 선택을 다국어 가운데 정렬과 6종 시각 도움말로 개선했습니다. [구현 화면 및 검증](ui-reviews/launcher-system/README.md). 자동 121개, Windows Qt 100~200% 확인. 실제 호스트 동작 재시험 및 후보 재패키징은 하지 않았습니다.

- **복사 레이어 편집** 영역을 미리보기 안에 두고, 반전·회전과 실행 취소·다시 실행을 두 줄로 구분했습니다. 아이콘과 이름을 함께 표시하고 눌림·포커스·비활성 상태를 정리했습니다. 관련 테스트 25개와 세 언어의 Windows Qt 100~200% 좁은 창 확인을 완료했습니다. [편집 도구 전후 비교](ui-reviews/copied-layer-editing.md). 기존 EXE/ZIP 및 운영은 변경하지 않았습니다.

- 다크 시각 체계를 적용했습니다. 미리보기·변형, 전송 옵션, 양방향 작업, 진단을 구분하고 경고 가이드의 이점·상태·주의·계속 버튼을 시각적으로 분리했습니다. 연결 선택 및 경고 검토의 별도 진입 경로와 안전 조건은 유지했습니다.
- [다크 UI 전후 비교](ui-reviews/dark-workspace.md) · [원본 HTML/PNG 시안](design-references/product-ui.md). Windows Qt에서 세 언어·100~200% 좁은 창 배치를 확인했습니다. 운영 버전과 기존 후보 바이너리는 그대로입니다.

- 개발 소스의 공식 제품 표시명: **Photoshop ↔ Aseprite**. 다음 배포 인계 설명: “Photoshop과 Aseprite 사이에서 레이어와 프레임을 손쉽게 주고받고 정렬합니다.”
- UI·Splash·EXE 버전 리소스 소스에 반영했습니다. `ps2ase`, `bridge_ui.exe`, 기존 아이콘과 APPDATA 설정/스크립트 위치는 유지합니다. 운영 0.3.6 카탈로그와 이전 0.3.7-rc1 ZIP/EXE는 변경하지 않았습니다.
- 방향별 전송 행, 아이콘 변형 도구, 기본 접힘 진단, 4단계 진행 표시와 별도 탐색 영역을 적용했습니다. 경고 변경의 동의·백업·종료 확인과 Trust 확인은 종전과 같습니다.
- 자동 116개와 Windows Qt 좁은 창·세 언어·100~200% 배율 검증. 실제 호스트 재검증 및 새 패키지 제작은 하지 않았습니다. [화면 검토](ui-reviews/product-ui.md) · [참고 시안](design-references/product-ui.md).

### 초기 설정 및 메인 UI 후속 변경 (2026-11-24)

- Photoshop 연결 선택과 선택 버전의 경고 변경 검토를 분리했습니다. 경고 유지 권장, 명시적 동의, Photoshop 종료 및 재시작 요건은 유지했습니다.
- Aseprite 안내를 설치 → Trust → F4/F5 확인 순서로 정리했습니다. 메인 화면의 진단 도구는 기본 접힘이며 로그 기록과 DEBUG 상태는 유지합니다.
- 자동 테스트 115개 통과. [Windows Qt 소스 화면 검토](ui-reviews/setup-ux.md). 실제 호스트 전송은 이전 후보의 결과를 재사용했고, 이번 UI 변경은 아직 EXE/ZIP에 반영하지 않았습니다. 운영 0.3.6과 검증 후보 0.3.7-rc1은 그대로입니다.

호스트 관련 README 및 bridge_ui.spec를 따릅니다. Photoshop과 Aseprite는 별도 설치가 필요합니다. [공통 배포 절차](https://github.com/rodetoast/southpaw-development-hub/blob/main/docs/RELEASE_GUIDE.md)

**다음 단계** 아래 2027 검증 후보를 런처 담당자에게 인계하고 별도 승인 후 직원 배포합니다. 운영은 아직 0.3.6입니다.

## 2026-11-26 F5 차단 복구 및 미리보기 확대

- 실제 설치본/F5 할당과 Bridge 설정을 대조했습니다. 기존 Lua에서 열린 연습 탭의 파일을 디스크에서 제거하면 유효한 설정으로도 사용자와 동일한 오류가 발생했습니다. 신고 당시 탭은 이미 닫혀 있어 그때의 세부 분기는 확정하지 않았습니다. 세션 토큰·정규화 경로·파일 읽기 검증을 추가하고 만료/접근/설정/출력 실패를 구분합니다.
- 설치 버튼 바로 옆의 종료 안내와 자동 상태 확인, 파일 열기부터 시작하는 F5 흐름 및 실제 스크립트 결과 표시를 적용했습니다. 작은 픽셀아트의 최근접 자동 확대와 가변 미리보기 높이를 적용했습니다.
- [재현·자동 검증과 대표 화면](ui-reviews/f5-recovery-preview/README.md). 격리 Aseprite 1.3.18.6의 실제 결과를 Qt 가이드가 받아 F4 연습까지 진행했습니다. 사용자 선택에 따라 실제 프로필 물리 F5와 스크립트 업데이트는 미실시입니다. 운영 0.3.6 및 기존 0.3.7-rc1 유지; 빌드 미실시.

## 2026-11-26 연습 흐름 재검증과 온보딩 개선

- 승인용 PNG가 실제로 복사됐지만 일반 클립보드와 활성 가이드 모두에서 제외된 원인을 실사용 작업 파일 11건으로 확인했습니다. 별도 승인용 문서를 없애고, 제공된 사용자 예제의 세션 복사본에서 **생성 즉시** F5 결과를 받습니다. 프레임 1·3 사용과 빈 2번 프레임 복구를 안내합니다.
- 소개 페이지, 저장된 Photoshop 경고 선택 표시, 권한 안내, 실제 타임라인·버튼 위치와 캐릭터 편집 그림을 추가했습니다. 일반 클립보드·이력과 가이드 F4/F5는 계속 분리되며 예전 Lua의 개발 PC 전용 경로를 제거했습니다.
- [실제 구현과 시안 비교](ui-reviews/onboarding-redesign/README.md). Windows Qt 소스와 실제 Photoshop 2027 및 격리 Aseprite 1.3.18.6을 연결해 F5→F4→점검표를 검증했습니다. 물리 단축키와 최초 권한 승인, 새 패키지 실기동은 미검증입니다. 운영 0.3.6 및 기존 0.3.7-rc1은 변경하지 않았습니다.

## 2026-11-26 사용자 피드백 반영

- F4/F5 성공 시 Aseprite 콘솔을 열지 않습니다. F4는 잘못된 클립보드와 누락·손상 복사본을 문서 변경 전에 거부합니다. 가이드에서 F5 결과를 받은 뒤 F4 전용 Photoshop 원본과 빈 Aseprite PNG를 준비합니다. 전용 데이터와 대상 문서·실행 토큰 확인으로 일반 클립보드와 편집 이력을 보호합니다.
- 실행 경고를 켜고 끌 수 있으며, 파일 설정과 실제 적용 여부를 분리합니다. Aseprite 파일과 단축키는 시작 시 쓰지 않고, 설치·복구 시 사용자 확인 및 백업 후 반영합니다. 경로 다시 찾기, 메인 화면 정렬 기억하기, 다국어 그림 도움말과 실행 승인 안내를 추가했습니다.
- [변경 화면·검증 범위](ui-reviews/practice-lessons/README.md): 실제 Photoshop 2027의 연습 원본 차단·추출, Aseprite 배치의 정상/거부/결과 수신 및 자동 테스트를 확인했습니다. 새 가이드 전체의 물리 키 입력·새 Trust 승인은 미검증입니다. 운영 0.3.6, 기존 0.3.7-rc1 유지. 신규 빌드·ZIP 없음.

## 2026-11-25 개발 PC 실사용 검증

- 소스 `14391c6`을 Windows에서 직접 실행했습니다. Photoshop 2027(28.0.0)과 Aseprite 1.3.18.6의 기존 사용자 환경에서 합성 문서만 사용해 F5 결과 수신, 유효한 Photoshop 복사본의 F4 붙여넣기, 동일 세션의 점검표 유지, 가이드 종료 후 Normal/중앙 기준 양방향 전송을 확인했습니다.
- [실기동 결과와 재현 절차](ui-reviews/setup-practical-check/HOST_VALIDATION.md): Aseprite 완료 콘솔이 다음 입력을 막으며, 브리지 데이터가 아닌 일반 텍스트에서 F4가 Lua JSON 오류를 표시합니다. 두 문제는 기록만 했습니다. 최초 Trust 승인, 물리 키보드 스위치, 이번 소스의 패키징 실행은 검증하지 않았습니다. 운영 0.3.6 및 기존 0.3.7-rc1을 유지했습니다.

## 2026-11-25 초기 설정 가이드 마무리

- Aseprite 제품·경로·실행 상태, 스크립트 설치·단축키 등록·Trust를 구분하고 확인 SVG와 F4/F5 키캡을 적용했습니다. 실행 경고는 Photoshop 쪽 복사·붙여넣기의 승인 비용, 선택 버전 전체 외부 JSX에 대한 영향과 변경 조건을 나눠 안내합니다.
- Aseprite가 종료된 것으로 확인되면 테스트 PNG 하나만 직접 열기를 요청할 수 있습니다. 실행 중이거나 확인할 수 없거나 직접 열기에 실패하면 폴더로 안내합니다. 화면에서 내부 파일명은 기본으로 숨깁니다.
- 준비·대기·일부 확인·완료를 구분하고 정상 종료 후 마무리 점검표에 결과를 유지합니다. 다시 테스트 시 초기화하며 대상 변경 시 관련 확인을 초기화합니다. F5는 결과 관찰, F4는 사용자 확인으로 표시합니다.
- 테스트의 Qt 버튼 연결 대상에 대한 생성 전 `Mock` 치환이 기존 접근 위반을 유발했습니다. 생성 후 스파이로 기존 시작 순서 검증을 유지했습니다. 가이드 자동 테스트 24개와 Windows Qt 100%·200% 합성 화면을 확인했습니다. 실제 PNG 탭 열기·물리 F4/F5·Trust는 재검증하지 않았습니다. [마무리 검토 갤러리](ui-reviews/setup-guide-finish/README.md)

## 2026-11-25 초기 설정 가이드 후속

- Photoshop 제품 카드와 관련 버튼을 같은 본문에 배치하고, 네 단계 번호 하나와 하단 이동 버튼을 유지했습니다. 다시 표시하지 않기는 확인 및 마침에만 표시합니다.
- Aseprite 경로·스크립트·단축키 등록·Trust·실제 테스트를 구분했습니다. 등록이 이미 확인되면 설치 버튼을 숨깁니다. Trust 안내는 단축키 테스트를 시작하지 않습니다.
- 이전 20초 타이머는 안내 문구만 바꿨습니다. 새 흐름은 PNG 준비와 결과 대기를 분리하고 시간 제한을 제거했습니다. 준비 완료 전에 존재한 복사 작업은 F5 결과로 세지 않습니다. F4 가능 여부는 클립보드 상태를 읽어 갱신하며, 붙여넣기 확인은 사용자 기록으로 표시합니다.
- 점검표에서 조치가 필요한 항목의 관련 단계로 돌아갈 수 있습니다. 기존 경고 안전 절차, 비모달 가이드, 보류된 설정 입력 병합 규칙 및 실제 전송 스크립트는 유지합니다.
- 가이드 자동 테스트 22개 통과, Windows Qt 100%·200% 합성 화면 확인. 기존 기준에서도 재현된 시작 순서 테스트의 접근 위반과 물리 F4/F5·실제 Trust 확인은 [검토 갤러리](ui-reviews/setup-guide-followup/README.md)에 기록했습니다. EXE/ZIP 재빌드 및 배포는 하지 않았습니다.

## 2026-11-24 Photoshop 2027 업데이트 후보

- 후보 제품 버전 **0.3.7**, 표시명/아이콘/`ps2ase`/`bridge_ui.exe`/기존 APPDATA 설정 위치 유지. 이전 개발 변경 전체와 원본 문서 보호 패치를 보존합니다.
- 개발 브랜치 `codex/photoshop-2027-candidate-20261124`의 격리 작업 사본을 사용했습니다. 기존 Desktop dirty main, v0.3.6 태그, 백업 patch 및 기존 dist/build는 변경하지 않았습니다.
- 실제 Photoshop 2027 제품 EXE는 내부 28.0, JSX runtime 28.0.0입니다. 2026도 설치되어 있고 generic COM은 2026을 가리킵니다. 2027 전용 COM 등록과 EXE CLI를 명시적으로 검증했습니다.
- 수정: 검증된 제품명의 연도를 사용하는 설정 폴더 탐지, spec의 작업 사본 상대 경로, 누락된 Splash 리소스 보존, EXE 제품/파일 버전 리소스, 신규/격리 회귀 및 실제 호스트 검증 도구.
- **113개 자동 테스트 통과, skip 0**. Python/JSX/spec 문법 및 whitespace 검사 통과. 2024~2027 설정 경로는 모의 테스트이며 실제 호스트 시험과 구분합니다.
- 실제 호스트: 세 Copy Mode x 세 정렬 9조합, 하위 폴더 선택, row/프레임 순서와 재사용, 빈 row, 투명 픽셀·좌표·opacity, Aseprite Copy -> Photoshop Paste를 합성 문서로 확인했습니다. 기존 사용자 문서는 저장/종료하지 않았습니다.
- 실제 Onefile: 새 clean build 실행, 2027 버전 선택 표시, Normal Copy/Preview와 역방향 Paste, 실패/timeout 후 복구를 확인했습니다. 역방향 4개 레이어의 알파와 렌더링 픽셀·좌표 비교 통과. 사용자 직접 JSX 승인, 보안 설정 변경 없음.
- **미검증**: 2026 및 이전 버전의 이번 실기동, 기존 Aseprite GUI F4/F5/최초 Trust 재시험, 모든 실제 DPI/Windows 환경, 대형/다양한 production PSD. 오류 8007의 근본 원인 해결을 주장하지 않습니다.
- 최신 상세 근거: [2027 검증 기록](PHOTOSHOP_2027_VALIDATION.md), [직원용 릴리스 노트](../RELEASE_v0.3.7.md). 소스 commit/후보 ZIP 해시는 패키징 후 인계 기록에 고정합니다.
- 운영 카탈로그/Latest/서명/태그/직원 설치는 수정하지 않았습니다. 후보와 운영 공개를 구분합니다.
- **후보 소스 commit** `74f57bbf9c01443d1eda6267559762a1088a9236`; 이후 문서 전용 commit은 코드/EXE를 바꾸지 않습니다. 후보 `ps2ase--0.3.7-rc1-74f57bb.zip` (55,955,225 bytes)과 EXE (56,345,607 bytes)를 생성·검증했습니다. 정확한 SHA-256 및 보존/실행 계약은 [런처 인계](RELEASE_0.3.7_HANDOFF.md)에 고정했습니다. 운영 공개는 아직 하지 않았습니다.
- **허브 동기화 완료**: 보호된 로컬 인계 패치와 최신 허브 main을 대조하고 [중앙 요약·프로젝트 목록 반영](https://github.com/rodetoast/southpaw-development-hub/commit/7b5c7fc8b51954c22ce4f6c10ad94826fcb3f224)을 원격에서 확인했습니다. 운영 후보 게시 여부는 이 동기화와 별개입니다.

[README.md](https://github.com/rodetoast/PS2ASE/blob/fee0a4e07e2131f256a1d0dda08473c85f59015d/README.md) · [bridge_ui.spec](https://github.com/rodetoast/PS2ASE/blob/fee0a4e07e2131f256a1d0dda08473c85f59015d/bridge_ui.spec) · [RELEASE_v0.3.7.md](https://github.com/rodetoast/PS2ASE/blob/fee0a4e07e2131f256a1d0dda08473c85f59015d/RELEASE_v0.3.7.md) · [개발 허브 요약](https://github.com/rodetoast/southpaw-development-hub/blob/main/projects/ps2ase.md)

## 2026-11-26 첫 실행 소개와 Photoshop 다중 레이어 실습

- 최초 소개를 연결 가이드와 분리하고, 읽기 전용 설치·스크립트·등록 상태와 작업/설정 선택을 추가했습니다. 기존 설정 숨기기, Trust 및 업데이트 안내를 유지합니다.
- 기본 미리보기는 동일한 Windows Qt 175% 조건에서 122 → 186 논리 픽셀로 확대했습니다. F5/F4의 시간 경과 기반 복구 노출을 제거하고 도움말 요청과 실제 오류를 구분했습니다. 격리 Aseprite의 실제 스크립트 메뉴를 보여 줍니다.
- 번들 PSD를 세션별로 복사하며 사용자의 다운로드 폴더에 의존하지 않습니다. 검증된 Photoshop CLI 열기 완료 후에만 연습 복사를 시작하고 정확한 탭을 다시 검사합니다. Photoshop 2027의 PNG/PSD 일반·연습 Normal 복사, 다른 탭 거부, Aseprite 1.3.18.6 배치의 네 cel과 가시 픽셀·알파·좌표를 확인했습니다.
- [검토 캡처·실제 호스트 검증 및 한계](ui-reviews/onboarding-guidance-followup/README.md). 자동 테스트 147개 통과. 최초 Trust, 실호스트 콜드 스타트와 물리 키 재시험은 미검증입니다. 운영 0.3.6 및 기존 0.3.7-rc1을 유지하고 새 빌드·ZIP·배포는 하지 않았습니다.

## 2026-11-27 F4 실습 경로와 세션 보호

- 실제 Windows GUI에서 8.3 TEMP 경로와 Aseprite의 긴 경로 차이로 기존 F4 안내가 나타나는 것을 재현했습니다. 긴 경로로 세션을 생성하고 대상·세션·만료·레이어 수 및 문서 조건을 검증합니다. 종료된 실습 탭은 일반 클립보드로 전환하지 않습니다.
- 실제 Aseprite 1.3.18.6에서 키 입력과 전용 가이드 버튼이 각각 4개 레이어를 붙여넣고 다른 수신 유형으로 기록되는 것을 확인했습니다. 남은 실습 탭 차단, 시험 데이터를 주입한 일반 GUI의 네 cel, 실제 고배율 Scripts·읽기 권한 화면을 확인했습니다.
- [재현 및 UI 기록](ui-reviews/f4-session-routing/README.md). 자동 테스트 148개 통과. 실제 사용자 설치 스크립트·Trust·클립보드는 변경하지 않았고 운영 0.3.6 및 기존 0.3.7-rc1을 보존했습니다. 새 빌드·ZIP·배포 없음.

## 2026-11-27 F4 최종 안정화

- 일반 폴더의 동명 PNG와 실제 실습 세션 경로를 구분하고, 버튼 요청은 nonce 소유권과 만료를 검사해 정상·오류·종료 경로에서 정리합니다. 늦게 들어온 버튼 결과를 F4 키 확인으로 기록하지 않습니다. 실행 중 Aseprite에는 외부에서 문서를 전달하는 지원 API가 확인되지 않아 F5/F4 모두 탐색기 대체를 유지합니다.
- [실제 일반 전송 및 비교](ui-reviews/f4-stability/README.md): Photoshop 2027에서 Bridge 복사 버튼, 실제 Windows 클립보드, Aseprite 1.3.18.6에서 F4 및 Bridge 메인 붙여넣기 버튼까지 합성 문서 두 개로 확인했습니다. 두 결과의 가시 RGBA·알파·좌표가 일치했습니다. 자동 151개 통과. 사용자 설치·단축키 및 운영 0.3.6/기존 0.3.7-rc1을 유지했고 새 빌드·배포는 하지 않았습니다.

## 2026-11-27 독립 검증 반영 및 클립보드 보호

- [테스트 PC 독립 보고서](https://github.com/rodetoast/PS2ASE/blob/36061a1a8c47e98a1c4ad2e6b78d722d8338727b/docs/ui-reviews/independent-windows-20261127/README.md)에서 재실행 시 이전 복사본이 일반 클립보드를 덮어쓰는 문제를 확인했습니다. 시작 시 이전 작업 폴더를 기준 목록에 넣어 자동 재게시하지 않으며, 현재 Windows 클립보드가 가리키는 유효한 복사 데이터는 보존합니다.
- 초기 설정의 Photoshop 없는 경로, Aseprite 타임라인과 권한 안내, 실제 충돌과 백업 안내를 보완했습니다. [이슈 #1 독립 재검증](https://github.com/rodetoast/southpaw-development-hub/issues/1#issuecomment-7212264991)에서 일반 텍스트/DIB 보존, 신규 F5 수신, 기존 유효 복사본 복원을 확인해 이슈를 닫았습니다.

## 2026-11-27 초기 설정 종료 안정화

- [이슈 #2](https://github.com/rodetoast/southpaw-development-hub/issues/2): 설정 저장과 실습 세션 무효화를 유지하면서 창 종료와 디스크 삭제를 분리했습니다. 잠긴 폴더는 강제로 삭제하지 않고 보류 사유를 기록합니다. 종료된 실습 탭은 실습 데이터가 디스크에 남아도 F5/F4와 일반 클립보드를 사용할 수 없습니다.
- F5 실습 결과가 관찰되면 성공 메시지와 일반 미리보기에 표시하지 않는 이유를 알립니다. 결과 관찰과 물리 F5 확인은 계속 별도로 기록합니다.
- 당시 자동 테스트 157개 통과. 이후 별도 PC에서 실제 Windows 삭제 잠금, 종료 신호, F5 보호 및 취소를 확인했습니다. 최종 F4 검증은 아래 기록을 따릅니다.

### 독립 검증 후속: 유니코드 실습 경로

- [독립 검증](https://github.com/rodetoast/southpaw-development-hub/issues/2#issuecomment-7215015926)에서 가이드 종료와 F5 보호는 통과했습니다. F4는 종료 표식 조회에 비교용 소문자 경로를 사용해 한글 경로에서 표식을 놓쳤습니다.
- F4의 파일 조회용 경로를 비교 키와 분리하고, F4/F5의 비교에서 ASCII 대문자만 변환합니다. F4는 시작과 트랜잭션 직전에 원문 경로로 종료 표식을 확인합니다. [배치 회귀 및 테스트 PC 인계](ui-reviews/guide-close-lock/README.md#유니코드-경로-후속-검증).
- [이슈 #2 최종 독립 재검증](https://github.com/rodetoast/southpaw-development-hub/issues/2#issuecomment-7216568479)에서 Windows 자동 F4 입력으로 잠긴 종료 탭 차단과 활성 탭 붙여넣기를 확인해 이슈를 닫았습니다. 물리 키 및 패키지 시험과는 구분합니다.
