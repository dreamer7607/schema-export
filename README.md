# DB 테이블/프로시저/뷰 명세서 도구 - 빌드 및 사용 안내

## 개요

MS SQL Server 또는 MySQL 카탈로그를 조회하여 테이블/프로시저/뷰 명세서를 엑셀로
자동 생성하고, 반대로 그 엑셀에 손으로 채운 설명(Description)을 실제 DB에 반영할
수 있는 SQL을 만들어주는 콘솔 도구입니다.

- **MS SQL Server**: `sys.extended_properties`의 `MS_Description`(설명)과 `FK_Ref`(논리 FK 정보)를 그대로 사용
- **MySQL**: 뷰는 코멘트 기능 자체가 없고, 프로시저 코멘트는 있어도 변경 시
  전체 재생성이 필요하고, 컬럼 코멘트는 변경 시 전체 컬럼 정의를 다시 써야 해서
  위험하므로, 별도 관리 테이블 `Schema_Description`에 JSON으로 저장 (아래
  "MySQL 지원 방식" 참고)

**핵심 원칙: 이 도구는 어떤 경우에도 실제 테이블/컬럼/인덱스/뷰/프로시저/사용자 지정 테이블 형식의
물리적 구조를 변경하지 않고, 물리 FK도 만들지 않습니다.** 다루는 것은 설명과 FK **정보**(메타데이터)뿐입니다.
DB에는 **읽기 쿼리만** 보내고, 반영/삭제/초기화 기능은 모두 SQL을 "생성"만 하며 DB에 직접 실행하지 않습니다.
생성된 SQL은 실행 전 반드시 직접 검토해야 합니다.

| | 설명(Description) | 논리 FK 정보 |
|---|---|---|
| MS SQL | `MS_Description` 확장 속성 | 같은 컬럼의 `FK_Ref` 확장 속성 (이름은 `config.ini`의 `fk_property_name`) |
| MySQL | 관리 테이블 `Schema_Description`의 TABLE/VIEW/PROCEDURE 행 | 같은 관리 테이블의 `object_type='FK'` 행 |

이 원칙은 "지금 생성되는 SQL이 우연히 그렇다"가 아니라 **코드로 강제**됩니다. 생성된 SQL은 파일로 쓰기 전에 안전장치(`check_metadata_only_sql`)가 검사해서
허용되지 않은 구문이 하나라도 있으면 파일 자체를 만들지 않습니다.

- 금지 구문(어디에 나오든 차단): `ALTER`, `DROP`, `TRUNCATE`, `FOREIGN KEY`/`CONSTRAINT`/`REFERENCES`, `RENAME`/`sp_rename`, 권한 변경, `MERGE`, `REPLACE INTO`,
  동적 SQL, 확장 프로시저, 외부 데이터 접근, `CALL`, `LOAD DATA`, 파일 출력, 서버/세션 제어와 서버 전역 설정 변경
- **`CREATE`는 MySQL 관리 테이블을 만드는 정확히 한 가지 형태(`CREATE TABLE IF NOT EXISTS Schema_Description ...`)만 허용**하고, 그 밖의 모든 `CREATE`(테이블, 인덱스, 뷰, 프로시저, 사용자 지정 테이블 형식 `CREATE TYPE` 등)는 차단
- 각 문장의 첫 단어가 허용 목록에 있어야 함 (MySQL: `SET`/`USE`/`INSERT`/`UPDATE`/`DELETE`/`SELECT`, MS SQL: `USE`/`IF`/`BEGIN`/`END`/`ELSE`/`EXEC`/`SELECT`). MySQL의 `SET`은 도구가 넣는 세션 머리말 2개와 정확히 같은 것만 허용
- `INSERT`/`UPDATE`/`DELETE`의 대상은 관리 테이블뿐이고, **`UPDATE`/`DELETE`는 `WHERE`가 반드시 있어야 함** (관리 테이블의 행 전체를 한 번에 지우거나 바꾸는 문장이 버그로 만들어져도 파일이 생기지 않음)
- MS SQL의 `EXEC` 대상은 확장 속성 프로시저뿐이고, 속성 이름은 `MS_Description`과 FK 속성 이름뿐 (`sp_dropextendedproperty`는 FK 속성만)

## 파일 구성

| 파일 | 역할 |
|---|---|
| `schema_export.py` | 메인 스크립트 (소스) |
| `style_template.xlsx` | 명세서 서식 원본. Table Schema 시트의 폰트/테두리/배경색/열너비를 그대로 복제하는 데 사용됨. **exe와 항상 같은 폴더에 있어야 함** (내용은 안 씀, 서식만 읽어감) |
| `erwin_template.xlsx` | ERwin 가져오기 엑셀의 빈 양식(머리글과 메모만 있는 5개 시트, 데이터 없음). 5번 메뉴가 읽는다. **exe와 같은 폴더에 있어야 함** (5번 메뉴를 쓰지 않으면 없어도 됨) |
| `config.ini` | 실행 시 기본값(DBMS 종류, 카탈로그, 패턴 등)을 미리 채워주는 설정 파일. **exe와 같은 폴더에 있어야 함** (없어도 동작은 함 — 그 경우 전부 직접 입력해야 함) |
| `build_Schema Export.bat` | `pip install pyodbc pymysql openpyxl pyinstaller` 후 `pyinstaller --onefile --console schema_export.py`를 실행하는 빌드 스크립트 (이번 변경으로 새 의존성은 없음) |
| `README.md`, `사용_설명서.md` | 기술 문서(이 문서), 사용자용 안내서 |
| `서버점검/` | (선택) 새 서버에서 처음 쓸 때 도구가 만드는 SQL이 그 서버에서 동작하는지 확인하는 점검 SQL 2개. 빌드/사용에는 필요 없고, 한 번 돌려 본 뒤 지워도 됨 |
| (실행 중 생기는 파일) | `error_log.txt`(오류 로그), `del_log.txt`, `fk_log.txt`, 결과 엑셀/SQL. 모두 exe와 같은 폴더에 만들어짐 |

## 1. 빌드 (인터넷 되는 Windows PC에서 1회만)

```powershell
pip install pyodbc pymysql openpyxl pyinstaller
pyinstaller --onefile --console schema_export.py
```

또는 `build_Schema Export.bat` 더블클릭 (패키지 설치 + 빌드를 한 번에 처리함). 빌드 완료 후 `dist\schema_export.exe` 생성됨.
(`pyodbc`/`openpyxl`이 exe 안에 통째로 번들링되므로, 아래 2번 배치 대상 VDI에는
Python이나 pip 설치가 전혀 필요 없습니다.)

## 2. VDI 반입 및 배치

다음 3개 파일을 **반드시 같은 폴더**에 위치시킬 것:
```
어느폴더\
  ├─ schema_export.exe
  ├─ style_template.xlsx
  └─ config.ini          (선택 사항이지만 있으면 편함)
```
실행 시 현재 작업 디렉토리(cwd)가 어디든 상관없이 **exe가 실제로 위치한 폴더**를
기준으로 이 파일들을 찾고, 결과물도 그 폴더에 생성합니다.

## 3. 실행 — 메인 메뉴

```
=== DB 테이블/프로시저 명세서 도구 ===
  1: 설명 수정 스크립트 생성 (대상 이름 지정 -> 설명만 입력하면 되는 SQL)
  2: 명세서 생성 (DB -> Excel)
  3: 설명 반영 SQL 생성 (Excel -> SQL)
  4: 테이블/뷰 FK 초기화 SQL 생성 (이름 지정 -> SQL)
  5: ERwin 등록용 엑셀 추출 (명세서 Excel -> ERwin 표준 엑셀)
작업 선택 [2]:
```

---

### 3-1. 명세서 생성 (DB → Excel)

**① 생성 범위 선택**
```
--- 생성 범위 선택 ---
  1: 전체 생성
  2: 설명 없는 항목만 생성 (테이블/컬럼/프로시저/파라미터 중 설명 미입력분, 테이블/컬럼은 논리명 미입력분 포함)
```
- **전체 생성**: 조건에 맞는 모든 테이블/프로시저/뷰를 전체 컬럼/파라미터와 함께 뽑음
- **설명 없는 항목만 생성**: 아래 기준으로 "하나라도 빠진 게 있으면" 포함하고, 그 중 **빠진 항목만** 표시함 (이미 완비된 컬럼/파라미터는 숨김). 완전히 다 채워진 테이블/프로시저/뷰만 통째로 제외됨.
  - 테이블: `테이블 설명 있음 AND 테이블 논리명 있음 AND 모든 컬럼의 설명·논리명 있음` 이 아니면 포함 (컬럼은 설명 또는 논리명이 빈 것만 표시)
  - 프로시저: `프로시저 설명 있음 AND 모든 파라미터 설명 있음` 이 아니면 포함
  - 뷰: `뷰 설명 있음 AND 모든 컬럼 설명 있음` 이 아니면 포함 (판단 기준은 테이블과 동일)
  - 이 모드로 뽑은 파일은 손으로 빈 칸만 채운 뒤 그대로 **3-2(설명 반영 SQL 생성)** 에 넣으면 됨
  - 파일명에 `_missing` 접미사가 붙어 전체 생성본과 구분됨 (예: `Golfzon Live Service_2026_missing.xlsx`)

**② config.ini 기본값 표시**

`config.ini`가 있으면 선택한 DB 종류(`[mssql]` 또는 `[mysql]`) 기준으로 로딩된 기본값을 먼저 보여주고, 이후 각 프롬프트에서
**엔터만 치면 이 값이 그대로 적용**됩니다. 잘못된 설정(키 오타, 줄 끝 주석, 도구 전용 키를 엔진 섹션에 쓴 경우 등)은 이때 한 번 경고로 알려줍니다.
```
[config.ini 기본값 로딩됨 - MS SQL Server]
  system_name       : Golfzon Live Service
  catalog           : GOLFZON_DB,V25_TOURNAMENT,HOLELOG
  table_include     : (없음 - 전체 대상)
  table_exclude     : _%
  proc_include      : sp_%
  proc_exclude      : _%
  view_include      : (없음 - 전체 대상)
  view_exclude      : (없음 - 제외 없음)
  table_type_include: (없음 - 전체 대상)
  table_type_exclude: (없음 - 제외 없음)
```
(`table_type_*`는 MS SQL에서만 표시됩니다.)

**③ DB 종류 선택** — DB 접속 정보를 입력하기 바로 직전에 선택합니다.
```
--- DB 종류 선택 ---
  1: MS SQL Server
  2: MySQL
```
- 기본값은 `config.ini`의 `dbms` 값을 따름 (기본 `mssql`)
- **MySQL 선택 시**: 뷰의 "구조 요약(참고용)" 로직·엑셀 서식·범위 선택(전체/설명 없는 것만)은
  MS SQL Server와 완전히 동일하게 동작합니다. 다른 점은 오직 설명 저장소뿐입니다
  (`MS_Description` extended property 대신 `Schema_Description` 테이블의 JSON) —
  자세한 내용은 아래 "MySQL 지원 방식" 참고

**④ 입력 순서**

*MS SQL Server 선택 시:*
1. System 이름 (기본값: `Golfzon Live Service`) — 결과 파일명에 사용됨
2. SQL Server 주소 (예: `MYSERVER\INSTANCE` 또는 `IP,PORT`)
3. DB Catalog 이름 — **콤마로 여러 개 지정 가능** (예: `GOLFZON_DB,V25_TOURNAMENT`). 카탈로그별로 각각 접속해서 조회하며, 하나의 엑셀 파일 안에 카탈로그마다 별도 탭으로 분리됨 (`Table Schema_GOLFZON_DB`, `Procedure Schema_V25_TOURNAMENT`, `View Schema_GOLFZON_DB` 등)
4. 접속 방식
   - `1`: AD 계정(Windows 통합인증) — 기본값
   - `2`: SQL Server 로그인 — ID 입력 후 비밀번호는 화면에 안 보이게 입력받음
5. 테이블 포함/제외 패턴 (콤마 구분)
6. 프로시저 포함/제외 패턴 (콤마 구분)
7. 뷰 포함/제외 패턴 (콤마 구분)
8. **사용자 지정 테이블 형식** 포함/제외 패턴 (콤마 구분, MS SQL 전용)

*MySQL 선택 시:*
1. System 이름
2. MySQL 서버 주소 (host) + 포트 (기본값 `3306`)
3. 데이터베이스 이름 — 콤마로 여러 개 지정 가능 (MS SQL Server의 카탈로그와 동일한 개념)
4. MySQL 로그인 ID / 비밀번호 (MySQL은 Windows 통합인증 개념이 없어 항상 ID/PW 입력)
5. 테이블 포함/제외 패턴
6. 프로시저 포함/제외 패턴
7. 뷰 포함/제외 패턴

**패턴 문법**
- `%` 또는 `*` 둘 다 와일드카드(임의 문자열)로 인식됨 (`*`는 자동으로 `%`로 변환)
- **`?`는 임의의 한 글자** 와일드카드 (서버 비교 도구와 같은 규칙). *기준본(이 변경 이전)에서는 `?`가 글자 그대로였으므로, 이름에 실제로 `?`가 들어간 객체를 패턴으로 고르던 경우에만 영향이 있습니다.*
- `_`(언더스코어)는 SQL 원래 문법상 "임의 문자 1개"를 뜻하지만, 이 도구에서는 항상 **리터럴 문자**로 취급하도록 자동 이스케이프함 — 즉 `sp_%`는 정확히 "sp_"로 시작하는 이름만, `_%`는 정확히 "_"로 시작하는 이름만 매칭됨
- 포함/제외 모두 비워두고 엔터만 치면 "전체 대상"으로 동작

**자동으로 제외되는 것들 (MS SQL Server)**
- `is_ms_shipped = 1`인 시스템 객체
- `sysdiagrams`, `dtproperties` (SSMS Database Diagrams 기능이 만드는 사용자 테이블 — 개체 탐색기가 "System Tables"로 따로 분류하는 것과 동일하게 처리). 뷰에는 이런 특수 제외 대상이 없음
- (MySQL은 `information_schema.TABLES.TABLE_TYPE`으로 이미 사용자 테이블/뷰만 걸러지므로 별도의 시스템 객체 제외 목록은 필요 없지만, 이 도구가 만드는 관리용 테이블 `Schema_Description` 자체는 명세서 대상에서 항상 제외됨)

**엑셀 서식 규칙**
- 원본 `style_template.xlsx`의 폰트/테두리/배경색/열너비를 그대로 복제
- 테이블/프로시저/뷰당 필드(파라미터) 개수만큼만 가변 높이로 생성 (빈 행 낭비 없음), 블록 사이 구분용 빈 행 1개만 삽입
- **Table Schema**: 8열 (Field ID/PK/Null/Type/Length/Default/FK/Field Description). **FK 열**은 물리 FK를 읽지 않고, 이 도구가 DB에 저장해 둔 **논리 FK 정보**를 채웁니다(저장된 것이 없으면 공란, 수기 입력용). 자세한 내용은 아래 "논리 FK" 참고
  - 전체 생성 문서는 FK 열 머리글이 `FK`, **설명 없는 항목만 문서는 `FK(제외)`**(FK를 읽지도 처리하지도 않음)
  - 전체 생성 문서에는 **숨김 9번째 열(`FK_Snapshot`)**이 추가됨: 문서를 뽑은 시점의 FK 값(칸을 비웠는지 판단하는 기준)
- **Table Type Schema**(MS SQL 전용, 사용자 지정 테이블 형식이 있을 때만): Table Schema와 같은 레이아웃, FK 열 머리글은 `FK(제외)`, 스냅샷 열 없음
- **Procedure Schema**: 7열 (Param ID/In-Out/Null/Type/Length/Default/Param Description)
- **View Schema**: Table Schema와 같은 8열 구조에, System/View Name/Description 다음에 **"구조 요약(참고용)"** 행이 하나 더 들어감 (아래 별도 설명 참고)
- DEFAULT 값은 SQL Server가 저장하는 이중괄호(`((0))`)를 벗겨서 `0`처럼 깔끔하게 표시
- 설명에 줄바꿈(`\n`, `\r`, `\r\n` 무엇이든)이 포함되면 자동으로 셀 줄바꿈(wrap) 처리 + 행높이 확장
- 테이블/프로시저/뷰 레벨 설명과 컬럼/파라미터 레벨 설명 모두 `sys.extended_properties`의 `MS_Description`에 이미 등록된 값이 있으면 자동으로 채워짐 (없으면 공란, 수기 입력용)

**View Schema의 "구조 요약(참고용)" 행**
- 사람이 채우는 항목이 아니라, 뷰 정의를 분석해서 **자동으로** 채워지는 참고 정보임 (전체 생성/설명 없는 항목만 생성 모드 둘 다에서 항상 채워짐)
- **AI를 전혀 사용하지 않고** 두 가지 방식으로 조립됨:
  1. **참조 테이블/뷰 목록**: `sys.sql_expression_dependencies` 메타데이터 조회 결과라 정확함
  2. **JOIN 종류 / WHERE / GROUP BY / DISTINCT / UNION / 집계함수(SUM·COUNT·AVG·MAX·MIN) 존재 여부**: `OBJECT_DEFINITION()`으로 가져온 뷰 정의 텍스트에 대한 키워드 매칭. 완전한 SQL 파서가 아니라 휴리스틱이므로, 주석/문자열 리터럴 안에 우연히 같은 단어가 있으면 오탐할 수 있음 — 그래서 "참고용"이며 실제 Description으로 취급되지 않음
- 뷰가 `WITH ENCRYPTION`으로 만들어져 정의 텍스트를 못 가져오는 경우, "(정의 텍스트 비공개 - WITH ENCRYPTION 등)"로 표시됨 (참조 테이블 목록은 암호화와 무관하게 나올 수 있음)
- **설명 반영 SQL 생성(3-2) 단계에서는 이 행을 완전히 무시함** — 절대 DB에 쓰이지 않음

**출력 파일명**: `{System 이름 - 파일시스템 금지문자(\/:*?"<>|)만 치환, 공백은 유지}_{생성연도}{_missing 여부}.xlsx`

---

### 3-2. 설명 반영 SQL 생성 (Excel → SQL)

앞서 만든(또는 손으로 채운) 명세서 엑셀을 분석해서, **Table Schema의 Field Description /
테이블 Description, Procedure Schema의 Description / Param Description, View Schema의
Field Description / 뷰 Description, Table Type Schema의 설명**(단, "구조 요약(참고용)" 행은 제외) 값을 읽어
`MS_Description` Extended Property를 추가/갱신하는 SQL을 생성하고, **FK 칸**(아래 "논리 FK")이 있으면 FK 정보를 저장/삭제하는 SQL도 함께 생성합니다.

```
=== 설명 반영 SQL 생성 (명세서 Excel -> SQL) ===
분석할 엑셀 파일명 [Golfzon_Live_Description.xlsx]:
```

**동작 방식**
- 분석 대상 파일은 exe와 같은 폴더에서 찾음 (절대경로 입력 시 그 경로 그대로 사용)
- 시트명이 `Table Schema_<카탈로그>` / `Procedure Schema_<카탈로그>` / `View Schema_<카탈로그>` / `Table Type Schema_<카탈로그>`
  형식이면 **탭 이름에서 카탈로그를 결정** (셀 안의 DB Category 값보다 우선). 접미사 없이
  시트명만(`Table Schema` 등) 있으면 셀 값으로 폴백
- 값이 비어있는 항목(설명 안 채운 칸)은 자동으로 건너뜀
- 카탈로그별로 SQL 파일을 분리 생성: `{입력파일명}_{카탈로그}_update.sql`
- 생성되는 SQL은 **멱등(idempotent)** — `IF NOT EXISTS`면 `sp_addextendedproperty`,
  이미 있으면 `sp_updateextendedproperty`. 몇 번을 실행해도 안전함
- 뷰는 `@level1type = N'VIEW'`로, 테이블은 `N'TABLE'`로 생성됨 (SQL Server가 공식 지원하는
  별개의 객체 타입이라 서로 구분해서 생성해야 함)
- 컬럼/파라미터의 내부 ID는 Python이 미리 알 필요 없이, `COLUMNPROPERTY(...)` /
  `SELECT parameter_id FROM sys.parameters ...` 서브쿼리로 **SQL Server가 실행 시점에
  직접 계산**하도록 만들어져 있어 안전함
- 작은따옴표가 포함된 텍스트(`O'Brien` 등)도 자동으로 SQL 이스케이프(`O''Brien`) 처리됨
- 블록 중간에 사용자가 가독성을 위해 빈 행을 끼워 넣어도(예: 필드 많은 테이블에서 그룹 구분) 안전하게 파싱됨 ("System" 라벨 행을 블록 경계 기준으로 삼음)
- **주의**: 스키마명은 `config.ini`의 `mssql_schema`(기본 `dbo`) 한 값으로 가정함 (명세서 자체가 스키마 정보를 따로 담지 않음). 다른 스키마를 쓰시면 그 값을 바꿔서 다시 생성하세요. 생성된 SQL 첫머리에 이 가정이 주석으로 남습니다. (단, 2번 메뉴가 사용자 지정 테이블 형식의 컬럼 설명을 읽을 때와 메뉴 4이 FK를 지울 때는 객체가 실제로 속한 스키마를 사용합니다)

**MySQL을 선택한 경우**, 위 내용 중 `MS_Description`/`sp_addextendedproperty` 관련
설명만 아래 "MySQL 지원 방식"으로 대체되고, 나머지(빈 값 스킵, 작은따옴표 이스케이프,
빈 행 안전 파싱, 카탈로그별 파일 분리 등)는 전부 동일합니다.

---

## 논리 FK (물리 FK가 없는 DB의 참조 관계 기록)

물리 FK 제약은 **만들지 않고**, "이 컬럼은 저 테이블의 이 컬럼을 가리킨다"는 정보만 메타데이터 자리에 저장합니다.

### 뷰도 테이블과 똑같이 FK를 관리한다

**뷰 컬럼에도 FK를 적을 수 있고**, 테이블과 같은 규칙으로 처리됩니다(View Schema 시트의 `FK` 열). 이전 버전은 뷰 시트의 FK 칸을 읽고도 "사용하지 않아 무시함" 참고 메시지만 남기고 버렸습니다.

- **엑셀**: 뷰 시트도 전체 생성이면 머리글이 `FK`이고 **숨김 스냅샷 열(`FK_Snapshot`, I열)** 이 있으며, "설명 없는 항목만" 문서는 머리글이 `FK(제외)`입니다(FK 처리 없음).
- **MS SQL**: 뷰 컬럼의 확장 속성 `FK_Ref`(`@level1type = N'VIEW'`, `@level2type = N'COLUMN'`)에 저장합니다. 테이블 FK는 `TABLE` 수준이고 설명(`MS_Description`)과 별개입니다. 뷰 컬럼 설명을 저장하던 것과 같은 방식입니다.
- **MySQL**: 관리 테이블의 FK 행(`object_type='FK'`, `object_name`=뷰 이름)에 저장합니다. 테이블과 뷰는 한 DB 안에서 이름 공간이 같아서 이름이 겹치지 않습니다.
- **칸 검사, 오류 규칙, 여러 참조, 스냅샷, 칸 비우기(조건부 삭제), 4번 메뉴(초기화)** 모두 테이블과 같습니다. 뷰의 칸 형식 오류는 그 뷰의 FK 전체를 이번 반영에서 제외합니다.
- **MySQL FK 고아 판정**: FK 행의 "자식"은 테이블 또는 뷰입니다. 뷰를 빼면 뷰의 FK 행이 "자식이 DB에 없음"으로 오판되어 정리 SQL이 지우므로, 실제 DB에 있는 뷰와 그 컬럼을 자식으로 인정합니다.
- 뷰는 **부모**도 될 수 있습니다(`log_play_hole.ph_code`처럼 뷰를 가리키는 FK, 뷰가 다른 뷰를 가리키는 FK).
- 화면 문구는 `[FK 칸 검사] 테이블/뷰 N개에서 FK 칸 M건 확인`처럼 테이블과 뷰를 함께 셉니다.

### FK 칸 형식 (Table Schema와 View Schema의 FK 열)

| 값 | 의미 |
|---|---|
| `부모테이블.부모컬럼` | 예: `orders.order_id` |
| `관계이름:부모테이블.부모컬럼` | 예: `FK_OI:orders.order_id` (복합 FK는 같은 관계이름을 컬럼마다 적음) |
| `참조, 참조, ...` | **한 칸에 참조를 여러 개**: 예 `event_main.em_code, flexible_event_main.em_code` (한 컬럼이 여러 부모 테이블을 가리킬 때) |

- 관계이름 구분자 `:`, 참조 구분자 `.`, 여러 참조 구분자 `,`는 `config.ini`의 `fk_relation_sep`, `fk_ref_sep`, `fk_multi_sep`로 바꿀 수 있음
- **한 칸에 참조 여러 개**(구분 문자 `fk_multi_sep`, 기본 `,`; 쉼표 뒤 공백은 있어도 없어도 됨):
  - 각 참조는 위의 한 칸 규칙(관계이름은 선택)으로 검사하고, **참조마다 독립된 관계**가 됩니다. 한 칸에서 나온 참조는 같은 컬럼이어도 오류가 아닙니다.
  - 저장 값은 칸 문자열 그대로(정규형 `a.x, b.y`)이고 저장 위치/형식(`FK_Ref` 속성, JSON 값)은 바뀌지 않습니다. 참조 하나인 칸은 이전과 완전히 같습니다.
  - 빈 조각(`a.x,,b.y`, 끝의 쉼표)과 같은 참조의 중복(`a.x, a.x`)은 오류입니다. 전체 길이는 정규형 기준 4000자 이내(MS SQL 확장 속성 한계)입니다.
  - **한계**: 한 칸의 여러 참조를 **복합 FK의 한 컬럼**으로 쓰려면 `FK_X:t.a, u.b`처럼 참조마다 관계이름을 직접 적어야 하고, 같은 관계이름을 한 칸에 두 번 쓰는 것은 오류입니다. **같은 컬럼을 서로 다른 두 칸에 쓰는 것은 여전히 오류**입니다. 이름에 쉼표가 든 테이블/컬럼은 쓸 수 없습니다(구분 문자를 바꾸면 됨).
- 관계이름/부모 테이블/부모 컬럼은 각각 128자, MS SQL 확장 속성은 전체 4,000자까지 (넘으면 오류)
- 칸 검사(`collect_fk_from_blocks`)는 **테이블 단위**로 동작: 오류가 하나라도 있으면 그 테이블의 FK는 통째로 제외(복합 FK의 일부만 반영하면 의미가 달라지므로), 부모 테이블/뷰/컬럼이 **엑셀 안에 없는 것은 경고**(반영은 막지 않음). 부모 확인은 **엑셀 전체**(실제 물리 구조에서 뽑은 문서)가 기준이라 **다른 카탈로그의 테이블과 뷰도 있는 것으로 봅니다**(같은 이름이 여러 곳에 있으면 같은 카탈로그의 것이 우선). 엑셀 어디에도 없는 부모만 경고합니다
- 같은 카탈로그에 같은 테이블 블록이 둘 이상(병합 파일 등)이고 FK 값이 있으면 어느 것이 맞는지 알 수 없어 오류
- 결과는 화면에 요약되고 오류/경고/삭제/참고가 있으면 `fk_log.txt`(설정 가능)에 누적 기록됨. 화면은 15줄까지(오류 → 삭제 → 경고 → 참고 순)
- FK 칸이 하나도 없는 문서는 이 검사가 아무것도 출력하지 않음 (FK를 안 쓰는 사용자는 변화 없음)

### 저장 형식

- **MS SQL**: 컬럼의 확장 속성 `FK_Ref`(이름은 `fk_property_name`)에 위 칸 값을 그대로 문자열로 저장. 설명 `MS_Description`과 별개의 속성이라 서로 영향을 주지 않음. 테이블 컬럼은 `TABLE`, 뷰 컬럼은 `VIEW` 수준
- **MySQL**: 관리 테이블에 `object_type='FK'` 행을 두고 `{"fks": {"컬럼": "관계명:부모테이블.부모컬럼"}}` JSON으로 저장 (설명 행과 같은 `object_name`이어도 별개 행)

### 추출 (2번 메뉴, 전체 생성)

- 저장된 FK를 FK 칸에 채웁니다. **지금의 칸 형식 검사를 통과하지 못하는 값(예: DB에 수작업으로 넣은 깨진 값)은 칸에 채우지 않고** 테이블.컬럼과 사유를 경고로 알립니다(그대로 채우면 그 문서를 다시 반영할 때 FK 오류가 되기 때문)
- 숨김 열 `FK_Snapshot`(9번째 열, I열)에 **뽑은 시점의 FK 값**을 같은 값으로 기록
- **뷰도 같은 방식으로** 저장된 FK를 FK 칸과 스냅샷에 채웁니다(MS SQL은 뷰 컬럼의 `FK_Ref`, MySQL은 FK 행).
- 저장된 FK의 부모 테이블/뷰/컬럼이 **이번 실행의 모든 카탈로그(데이터베이스)** 안에 있는지 확인해서, 어디에도 없는 것만 경고합니다(`[FK 참조 확인]`, `fk_log.txt`에도 기록). 카탈로그마다 테이블과 뷰의 컬럼 목록을 읽어 두었다가 **모든 카탈로그를 읽은 뒤 한꺼번에** 확인하므로, 다른 카탈로그의 테이블이나 뷰를 가리키는 정상적인 FK는 경고가 나지 않습니다(반영의 엑셀 전체 기준과 같은 기준). 같은 이름이 여러 곳에 있으면 그 FK가 속한 카탈로그의 것이 우선입니다. 오류가 아니라 경고이고, 값에 참조가 여러 개이면 참조마다 확인합니다. 이 확인용으로 카탈로그마다 읽기 전용 쿼리가 1번 늘어납니다(FK를 안 쓰는 사용자도 화면에는 변화 없음)
- 요약에는 "이번 실행의 테이블 패턴에 걸리지 않아 문서에 나오지 않은 테이블의 FK"(삭제 대상 아님)와 MySQL의 "DB에 없는 테이블/컬럼의 FK"(고아, 건수만 알림)가 구분되어 나옴
- DB에 FK가 하나도 저장되지 않았으면 요약도 추가 쿼리도 없음
- MS SQL은 카탈로그당 FK 읽기 쿼리 1번(`MSSQL_FK_READ_SQL`), 형식이 있으면 형식 조회 1번 + 형식당 컬럼 설명 읽기 1번. 모두 `SELECT`이며 값은 파라미터로 바인딩

### 삭제 (칸을 비우기)

- **삭제 후보** = FK 칸은 지금 비어 있는데 **같은 행의 스냅샷에는 값이 있는** 컬럼. 칸에 값이 있으면(같든 바뀌었든) 삭제가 아니라 저장/갱신
- **조건부 삭제**: 생성되는 SQL이 "DB의 현재 값이 스냅샷과 정확히 같을 때만" 지움. 문서를 뽑은 뒤 다른 사람이 FK를 바꿨다면 그 컬럼은 지워지지 않음
  - MySQL: 경로를 쓰지 않는 `JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT(컬럼, 값)))`로 비교(컬럼 이름에 `-`나 역슬래시가 있어도 안전), 키 삭제는 `JSON_MERGE_PATCH`의 NULL 패치, 마지막 FK까지 지워 `fks`가 비면 그 FK 행도 삭제(`JSON_LENGTH(description, '$.fks') = 0`)
  - MS SQL: `Latin1_General_BIN2`로 값이 정확히 같은지 확인한 뒤 `sp_dropextendedproperty` (이미 없으면 아무 일도 안 함)
- **지우지 않는 경우**: 스냅샷이 없는 문서(옛 파일, 스냅샷 열을 지운 경우), `FK(제외)` 문서, 오류가 있는 테이블, 중복 블록. 이 경우 칸이 비어 있어도 아무것도 지우지 않음
- 복합 FK(같은 관계이름 + 같은 부모 테이블에 컬럼이 둘 이상)의 일부 컬럼만 비우면 **경고**(막지는 않음)
- **문서에서 그 컬럼의 행 자체를 지운 경우**는 삭제 대상이 아님(칸을 비운 것과 구분). 칸을 공백만 넣은 것은 비운 것으로 봄
- **숨김 스냅샷 값이 FK 표기 형식에 맞지 않으면**(숨김 열을 고친 경우 등) 그 컬럼은 삭제 대상에서 빼고 참고 메시지로 알림
- 같은 카탈로그에 같은 테이블 블록이 둘 이상이고 스냅샷에 값이 있으면(병합 파일 등) 어느 쪽이 맞는지 알 수 없어 **오류로 알리고 삭제하지 않음**
- 삭제 대상은 화면과 `fk_log.txt`에 이전 값과 함께 `[삭제]`로 기록됨

### 메뉴 1 — 설명 수정 스크립트 (`run_edit_description`)

엑셀 없이 대상 하나의 설명만 고치는 간단한 메뉴입니다. DB에는 접속하지 않고 SQL만 만듭니다.

- 프롬프트 순서: DB 종류 → DB(카탈로그) 이름(기본값은 `config.ini`의 첫 카탈로그) → 스키마(MS SQL만, 기본 `mssql_schema`) → 객체 종류 → 대상 이름(콤마로 여러 개, 컬럼/파라미터 종류는 부모 이름 + 하위 이름 목록)
- 객체 종류 8가지: 테이블, 테이블 컬럼, 프로시저, 프로시저 파라미터, 뷰, 뷰 컬럼, **사용자 지정 테이블 형식, 형식 컬럼(MS SQL 전용)**
- 결과: 화면에 스크립트 출력 + `{System}_{DB}_desc_edit.sql`. 한 번에 최대 `EDIT_MAX_TARGETS`(50)개. 이름에 줄바꿈/제어 문자가 있거나 스키마/카탈로그 이름이 안전하지 않으면 그 이유를 알리고 파일을 만들지 않음
- 사용자가 채우는 곳은 **`SET @DescriptionValue = N'';`(MS SQL) / `SET @DescriptionValue = '';`(MySQL) 한 줄의 따옴표 안**뿐입니다.
- **MS SQL 스크립트 형태**: 변수 선언(`@DescriptionValue`, `@TableName`, `@ColumnName`, `@ProcedureName`, `@ParameterName`, `@ViewName`, `@TypeName`) → `IF EXISTS`(없으면 `ELSE`) → `sys.sp_updateextendedproperty` / `sys.sp_addextendedproperty` → `GO`. 대상마다 한 배치(GO로 끝남)라 변수 이름이 겹치지 않음
  - 존재 확인: 테이블/뷰/프로시저/컬럼은 `ep.class = 1`, 프로시저 파라미터는 `ep.class = 2`, 사용자 지정 테이블 형식과 형식 컬럼은 서버에서 확인된 `sys.fn_listextendedproperty`(`TYPE`, `TYPE` + `COLUMN`)
- **MySQL 스크립트 형태**: 사용자 변수 `@DescriptionValue` → 관리 테이블에 행 보장(`INSERT ... ON DUPLICATE KEY UPDATE object_name = object_name`) → `UPDATE ... SET description = JSON_MERGE_PATCH(description, JSON_OBJECT(...@DescriptionValue...)) WHERE ...`. 이름은 변수가 아니라 문자열 리터럴로 씁니다(사용자 변수를 컬럼과 비교하면 서버/연결의 콜레이션이 다를 때 `Illegal mix of collations` 오류가 날 수 있어서). 키는 경로 없는 `JSON_OBJECT`라 이름이 `-`로 시작해도 안전합니다.
- **안전장치**: 이 스크립트는 변수 선언(`DECLARE`)과 변수 대입(`SET @...`)을 쓰는데, 안전장치는 이를 풀어주는 대신 **이 도구가 쓰는 변수 이름과 정확한 형태만** 허용합니다(다른 `DECLARE`/`SET`, 커서, 동적 SQL은 계속 차단). 사용자가 입력 줄을 채운 뒤의 파일은 **도구가 다시 검사하지 않습니다**(사용자 책임).
- 입력 규칙(MySQL, MariaDB에서 실제 실행해 확인): 작은따옴표는 `''` 두 개, 역슬래시는 `\\` 두 개, 줄바꿈은 `\n`. 역슬래시를 한 개만 쓰면 `\b` 등이 다른 문자로 해석됩니다.
- **클라이언트 한계(MySQL)**: 사용자가 채운 설명이 **역슬래시로 끝나면** Azure Data Studio를 흉내 낸 단순 문장 분리기가 문자열이 안 닫혔다고 보고 뒤의 문장을 삼킵니다(서버 자체는 정확히 저장). 그때는 `CONCAT('경로', CHAR(92))`처럼 끝의 역슬래시를 `CHAR(92)`로 이으면 세 분리기에서 모두 일치합니다(확인함). 생성 직후 스크립트는 세 분리기에서 항상 일치합니다. MS SQL은 역슬래시를 이스케이프로 쓰지 않아 해당 없음. (MS SQL의 줄바꿈 이어쓰기(`NCHAR`)는 문법상 맞는 안내이며, 실서버 점검은 줄바꿈 없는 설명으로 했습니다.)
- **실서버 점검**: SQL Server 점검 `3s`~`3w`(테이블 update/add 두 분기, 컬럼 2개, 형식, 형식 컬럼)와 MySQL 점검 `4k`, `4l`(JSON 저장, 같은 이름의 뷰/테이블 행 분리)이 도구가 만든 스크립트를 채워서 실제로 실행합니다. **프로시저, 프로시저 파라미터, 뷰, 뷰 컬럼의 MS SQL 스크립트는 점검 파일에서 실행해 보지 못했습니다**(점검용 프로시저/뷰를 만들어야 해서 이전에 허락받은 범위(테이블)를 넘기 때문). 같은 생성 함수에서 객체 종류만 다른 것이라 위험은 낮지만, 처음 쓸 때 한 번 확인하세요.

### 메뉴 4 — 테이블/뷰 FK 초기화 (`run_fk_reset`)

- 입력: DB 종류, System 이름, 접속 정보, 카탈로그(콤마로 여러 개), 테이블/뷰 이름 패턴(뷰의 FK도 같은 패턴 하나로 고름). **프로시저/형식 패턴은 묻지 않음**
- 패턴은 `%`/`*`(여러 글자), `?`(한 글자), `_`(글자 그대로), 콤마로 여러 개, 대소문자 무시. **저장된 FK가 있는 테이블 이름**을 고르는 데만 쓰이고, **삭제 SQL에는 조회된 정확한 이름만** 들어감(와일드카드 없음)
- **전체**(빈 입력, 또는 `%`/`*`만 입력)는 확인을 두 번(조회 전 "전체 FK가 지워집니다", 조회 후 실제 대상 테이블 수 표시), 일부 패턴은 한 번. 거부(`y`/`yes`/`예`/`네` 이외 모두 거부, 빈 응답 포함)하면 아무것도 만들지 않고, **전체의 첫 확인에서 거부하면 DB에 접속하지도 않음**
- 지우는 것은 FK 정보뿐(MS SQL: `FK_Ref` 확장 속성, MySQL: FK 행). 설명과 업무 테이블은 건드리지 않음. MS SQL은 카탈로그에서 읽은 **실제 스키마**를 사용하고, 스키마 이름에 안전하지 않은 글자가 있으면 그 테이블만 제외하고 알림
- 지우기 전 값은 SQL 파일의 주석과 `fk_log.txt`에 남음. 결과 파일: `{System}_{카탈로그}_fk_reset.sql`
- 이 SQL은 조건부 삭제와 달리 **그 시점의 값과 상관없이 지움**(대상은 사용자가 화면에서 확인한 것)
- 일부 카탈로그에 접속하지 못하면 그 카탈로그는 조회하지 못했다고 알리고 나머지만 처리함. **모든 카탈로그에 접속하지 못한 경우**는 "FK가 없다"가 아니라 "접속에 실패해서 조회하지 못했다"고 따로 알림

### 사용자 지정 테이블 형식 (MS SQL 전용)

- 2번 메뉴(MS SQL)가 `Table Type Schema_<카탈로그>` 시트를 추가로 만듦(형식이 없으면 시트 없음). 형식 자체의 설명과 컬럼 설명을 담고, FK 열 머리글은 `FK(제외)`, 스냅샷 열 없음
- 대상 선택은 `table_type_include`/`table_type_exclude`(서버 비교 도구와 같은 키). 사용자가 만든 형식만(`is_user_defined = 1`)
- 3번 메뉴가 형식 자체와 컬럼의 설명을 확장 속성(`MS_Description`)으로 저장하는 SQL을 만듦. **형식을 만들거나 바꾸지 않음** (`CREATE TYPE`/`DROP TYPE`는 안전장치가 차단)
- **SQL Server 2022 실서버 확인 결과**: 형식 자체는 `@level1type = N'TYPE'`, 형식 컬럼은 `TYPE` + `COLUMN`이 추가/읽기 모두 됨. **`TABLE_TYPE`은 단독이든 `COLUMN`과 함께든 오류 15600**이라 쓰지 않음
- 컬럼 설명은 쓰기와 같은 방식(`sys.fn_listextendedproperty`, 수준 `SCHEMA` → `TYPE` → `COLUMN`)으로 읽음. 존재 확인도 이 함수로 해서 확장 속성이 저장되는 class에 의존하지 않음
- 반영에 쓰는 스키마는 `mssql_schema`. MySQL에는 이런 객체가 없어서 MySQL 반영에서는 이 시트를 무시하고 알림

## 논리명 (Logical Name: 테이블/컬럼의 한글 이름 등)

설명(Description)과 **별개로** 테이블과 컬럼의 논리 이름을 저장합니다(ERwin의 Business Name이 됩니다). 설명(`MS_Description`, `tbl_desc`/`columns`)은 건드리지 않습니다.

| 저장 위치 | 방식 |
|---|---|
| MS SQL | 테이블과 컬럼의 확장 속성 `Logical_Name` |
| MySQL | 관리 테이블 `Schema_Description`의 `TABLE` 행(설명과 같은 행) JSON에 `logical_name`(테이블)과 `logical_columns`(`{컬럼: 논리명}`) 키 추가. 참고로 이 JSON에는 설명만 있고 데이터 타입/크기는 저장하지 않습니다(그건 매번 DB에서 읽음) |
| 명세서 Excel | 컬럼 줄 **J열 `Logical Name`**(보임)과 **K열 `Logical_Snapshot`**(숨김). 테이블 논리명은 `Table Name` 줄의 J열(첫 줄 J열에 `Logical Name` 라벨), 스냅샷은 K열. 기존 열(A~I) 위치는 그대로 |

- **2번 메뉴(추출)**: 전체 생성 문서와 `설명 없는 항목만` 문서가 **같은 논리명 열(J/K)** 을 갖습니다(열 구성은 코드의 `spec_layout` 한 곳, 행 선택은 `select_rows_to_write` 한 곳에서 정하고 MS SQL/MySQL이 함께 씁니다). FK만 다릅니다(`설명 없는 항목만` 문서는 `FK(제외)`). MS SQL은 카탈로그마다 읽기 쿼리 한 번(`MSSQL_LOGICAL_READ_SQL`, 실제 존재하는 컬럼만), MySQL은 이미 읽은 관리 테이블 행에서 가져옵니다.
- **3번 메뉴(반영)**: FK와 같은 스냅샷 규칙입니다. **값이 바뀐 칸만** 저장하고(스냅샷과 같으면 건너뜀), 칸을 **비우면** 스냅샷에 값이 있을 때 "DB의 현재 값이 스냅샷과 같을 때만" 삭제합니다(문서를 뽑은 뒤 다른 사람이 바꾼 값은 지우지 않음). 스냅샷 열이 없는 문서는 값이 있는 칸만 저장하고 삭제는 하지 않습니다.
- **논리명 열이 없는 예전 문서**는 논리명을 아예 처리하지 않습니다(DB의 기존 논리명을 지우지 않음). 열이 있고 빈 칸일 때만 "비워서 삭제"로 봅니다.
- 앞뒤 공백은 제거해서 저장하고, 255자를 넘는 칸은 저장하지 않고 알립니다. `=`로 시작하는 논리명도 문자열로 저장됩니다.
- 안전장치는 `Logical_Name` 속성의 추가/갱신/삭제만 추가로 허용합니다(다른 이름의 속성, `MS_Description` 삭제는 여전히 차단).
- MySQL 고아 정리: 컬럼이 사라지면 그 컬럼의 `logical_columns` 키도 고아로 판정해 정리 SQL에 넣습니다(`del_log.txt`에도 기록).
- **빈 논리명은 DB와 명세서에 빈 채로 둡니다.** "빈칸이면 영문 물리 이름"은 **ERwin 엑셀을 만들 때(5번 메뉴)만** 적용합니다.
- 알려진 한계(기존 동작): **설명**이 `=`로 시작하면 명세서에 수식으로 저장되어 3번 메뉴가 읽지 못합니다(`data_only` 읽기). 이번에 새로 만든 논리명 열은 문자열로 고정해 이 문제가 없습니다. 설명 쪽은 이번 변경의 범위가 아니라 그대로 두었습니다.

## ERwin 등록용 엑셀 추출 (5번 메뉴)

명세서(2번 메뉴 전체 생성 결과)를 ERwin의 **MicrosoftExcel(Metadata Excel Format)** 브리지가 읽는 표준 엑셀로 바꿉니다. 데이터 흐름은 `DB → 명세서 → ERwin` 한 방향이고 **ERwin은 입력이 아닙니다.** (ERwin 쪽 "ExcelFile" 브리지는 다른 형식이라 이 파일을 읽지 못합니다.)

- 입력: 명세서 엑셀(기본값 `reflect_input_file`)과 만든 DB 종류(MySQL이면 타입을 SQL Server 어휘로 바꿈). 빈 양식은 `erwin_template.xlsx`.
- 출력: `{명세서 이름}_ERwin.xlsx`(Models, Packages, Domains, Constraints, Relationships 5개 시트. Models와 Relationships만 채움)와 `{명세서 이름}_ERwin_리포트.xlsx`. SQL은 만들지 않고 DB에 접속하지 않습니다.
- 논리명: `Logical Name` 열 → Business Name. 비어 있으면 영문 물리 이름. 설명은 **Comment 칸에만** 씁니다.
- 주제 영역은 전부 `<Main Subject Area>` 하나입니다(명세서에 주제 영역 정보가 없음). 스키마는 `_no_name_`이고, 명세서에 카탈로그가 둘 이상이면 DB 이름을 패키지 2단계에 넣고, 같은 이름의 테이블이 여러 카탈로그에 있으면 첫 번째 외의 것은 카탈로그 이름을 스키마로 씁니다.
- 관계 규칙(전부 고정값):
  - FK 칸마다 관계 하나(같은 관계 이름이면 복합 FK 한 관계). 한 칸의 여러 참조(다형 참조)는 부모마다 관계 하나.
  - 같은 자식이 같은 부모를 가리키는 FK 칸들이 **부모의 복합 PK 전체**와 정확히 일치하면 복합 관계 하나로 묶음.
  - **부모의 복합 PK 일부만 참조하는 관계는 제외**하고 리포트에 남김(ERwin 가져오기가 "키의 속성 개수가 같지 않다"는 일관성 오류를 내기 때문).
  - FK가 자식의 PK에 모두 포함되면 식별 관계(`Aggregation`), 아니면 비식별(`Association`). FK 컬럼이 NULL 허용이면 원본 카디널리티 `0..1`, 아니면 `1`, 대상은 `0..*`.
  - PK가 아닌 부모 컬럼을 가리키면 그 컬럼에 대체키(`AK_{테이블}_{컬럼}`)를 지정.
  - 자기 참조 관계는 유지. 부모가 명세서에 없는 FK(다른 DB 명세서의 테이블 등)는 제외하고 리포트에 남김.
- **뷰**: 뷰가 FK의 부모/자식이면 그 뷰를 "모델용 테이블"로 만듭니다. DB의 뷰에는 PK가 없어서 `erwin_view_pk`로 PK 컬럼을 알려 주고, 적지 않은 뷰는 FK가 참조하는 첫 컬럼을 PK로 씁니다(참조되는 컬럼이 둘 이상인 뷰만 지정이 필요).
- 관계 고유 ID는 입력이 같으면 항상 같습니다(다시 가져와도 같은 관계).
- 값은 모두 문자열 셀(공유 문자열)로 저장하고, `=`로 시작하는 값도 수식이 되지 않습니다.
- **ERwin 가져오기에서 확인한 것과 못 한 것**: 이전 시험 구성(v6)은 ERwin DM 12.0에서 가져오기가 성공했습니다. 이번 5번 메뉴가 만든 파일은 실제 명세서 3개로 만들어 v6 파일과 셀 단위로 비교했고, 의도한 차이(주제 영역, Business Name, 엔티티 Description 칸) 외에는 **차이가 0개**였습니다. 다만 **이번 구현이 만든 파일을 ERwin에서 직접 가져와 보지는 못했습니다.** 처음 쓸 때 가져오기 로그를 확인해 주세요.

## 오류 로그 (`error_log.txt`)

모든 단계의 오류를 한 파일에 자세히 쌓습니다(파일 이름은 `error_log_file`). 문제를 알릴 때 이 파일을 함께 보내 주세요.

- **기록하는 곳**: 설정 경고, 입력 오류, DB 접속, 조회, 엑셀/양식/SQL 파일 읽기와 쓰기, 안전장치의 SQL 차단, FK/논리명 검사 중 예외, 예상 못 한 예외(최상위). 같은 예외는 여러 단계를 거쳐 올라와도 한 번만 기록합니다. 삼키던 오류 중 문제 신호인 것(관리 테이블 읽기 실패, 깨진 JSON 행, 뷰 참조 목록 읽기 실패, 입력 끊김)도 경고로 남깁니다(동작은 그대로).
- **한 건의 내용**: 시각, 실행ID, 메뉴, 단계, 대상(카탈로그/파일/테이블 등), 오류 종류와 메시지, DB 오류 번호(SQLSTATE, 네이티브 코드, MySQL 오류 번호), 스택, 원인이 된 예외. **한 번 실행의 첫 항목 앞에는 실행 환경**(실행 파일, Python, OS, PC 이름, 계정, 라이브러리 버전, config.ini와 적용된 설정)이 붙습니다.
- **접속 실패**는 추가로 접속 대상(서버/포트/인스턴스, DB, 인증 방식, 사용자), 사용한 ODBC 드라이버와 설치된 드라이버 목록, 연결 문자열(비밀번호 가림), 소요 시간과 함께 **진단**을 남깁니다: 서버 이름 해석 결과와 포트 연결 확인(3초 제한, 접속이 실패했을 때만 같은 서버로 한 번 더 연결을 시도함). 이 사실들에서 뽑은 **원인 후보**(예: 이름을 못 찾음, 포트 거부/시간 초과, 로그인 실패 18456, DB 열기 권한 4060, 인증서 문제, MySQL 1045/1049/2003, MySQL 8 인증에 필요한 `cryptography` 패키지)를 적습니다. 후보는 추정이며 확정이 아닙니다.
- **비밀번호는 기록하지 않습니다.** 입력한 비밀번호는 로그에 어떤 모양으로 섞여도 `***`로 가려지고, `PWD=`/`password=` 모양과 URL 자격 증명도 값과 상관없이 가려집니다. (3자 이하의 값은 일반 글자까지 가리게 되어 등록하지 않지만 `PWD=` 모양은 가려집니다.)
- DB 접속에 **시간 제한 15초**를 둡니다(응답이 없을 때 끝없이 기다리지 않고 오류로 남기기 위함).
- 로그를 쓸 수 없어도(폴더 권한 등) 도구는 멈추지 않고 화면에 한 번만 알립니다. 5MB를 넘으면 `error_log.old.txt`로 바꾸고 새로 시작합니다. 프로그램이 끝나기 전에 이번 실행의 오류/경고 건수를 알려 줍니다.
- **접속에 성공한 카탈로그가 하나도 없으면** 예전에는 영문 예외(`At least one sheet must be visible`)로 끝났지만, 이제는 이유를 알리고 엑셀을 만들지 않고 끝납니다.
- 한계: 접속이 실패했는데 진단의 포트 연결 확인이 사내 보안 정책에 걸릴 수 있습니다(같은 서버로 연결을 한 번 더 시도). 화면의 오류 문구와 함께 로그를 보면 원인을 가리기 쉽습니다.

## MySQL 지원 방식

MySQL은 SQL Server의 Extended Properties 같은 범용 메타데이터 저장소가 없고,
객체 종류별로 코멘트 기능의 한계가 다릅니다:

| 대상 | MySQL 자체 코멘트 기능 | 문제점 |
|---|---|---|
| 테이블 | `ALTER TABLE ... COMMENT='...'` 지원 | 없음 (안전) |
| 컬럼 | `ALTER TABLE ... MODIFY COLUMN ... COMMENT '...'` 지원 | 컬럼의 타입/NULL/DEFAULT 등 **전체 정의를 다시 써야 함** — 실수로 물리적 정의가 바뀔 위험 |
| 뷰 | **없음** | 뷰 자체에 코멘트를 다는 기능이 MySQL에 아예 없음 |
| 프로시저 | `CREATE PROCEDURE ... COMMENT '...'` 지원 | 이미 만든 프로시저는 **DROP 후 전체 로직을 다시 CREATE**해야만 코멘트 변경 가능 |
| 파라미터 | **없음** | 파라미터 단위 코멘트 기능이 MySQL에 아예 없음 |

그래서 이 도구는 MySQL에서는 native 코멘트를 전혀 쓰지 않고, 별도 관리 테이블
`Schema_Description`에 JSON으로 저장합니다. **실제 사용자 테이블/뷰/프로시저 정의는
1바이트도 건드리지 않습니다.**

```sql
CREATE TABLE IF NOT EXISTS Schema_Description (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,   -- 'TABLE' | 'VIEW' | 'PROCEDURE' | 'FK'
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;
```
(`DEFAULT CHARSET=utf8mb4`는 서버/DB 기본 문자셋이 latin1이어도 한글 이름이 들어가도록 명시한 것입니다. 테이블 이름은 `config.ini`의 `mysql_meta_table`로 바꿀 수 있고, 바꿔도 기존 테이블의 데이터는 자동으로 옮겨지지 않습니다.)

**JSON 구조** (테이블/뷰는 동일한 모양, 프로시저는 `columns` 대신 `params`, FK 행은 `fks`):
```json
{"tbl_desc": "회원 테이블", "columns": {"id": "고유ID", "name": "이름"}}
{"fks": {"order_id": "FK_OI:orders.order_id", "order_seq": "FK_OI:orders.order_seq"}}
```

**동작 방식**
- 이 관리 테이블이 없으면, "설명 반영 SQL 생성" 단계에서 생성되는 SQL 맨 앞에
  `CREATE TABLE IF NOT EXISTS Schema_Description ...`가 자동으로 포함됩니다 —
  즉 **테이블이 없으면 생성부터 하고, 있으면 그대로 아래 정책대로 진행**됩니다
  (사용자가 직접 신경 쓸 필요 없음)
- "명세서 생성"(DB → Excel) 단계에서는, 이 테이블이 아직 없어도 에러 없이
  모든 설명을 공란으로 처리합니다 (최초 실행 시 당연히 있을 수 없는 상태이므로)
- 반영은 `INSERT ... ON DUPLICATE KEY UPDATE` + **`JSON_MERGE_PATCH`**로 이루어지며,
  **지정한 컬럼/파라미터 하나만 콕 집어 갱신**됩니다 — "설명 없는 항목만" 모드로
  일부 컬럼만 채운 엑셀을 반영해도, 이미 저장돼 있던 다른 컬럼 설명이 절대
  사라지지 않습니다 (실제 MariaDB와 MySQL 서버에 여러 차례 반영해서 검증 완료)
- MS SQL Server 쪽과 마찬가지로 **완전히 오프라인**으로 동작합니다 — 엑셀만 분석해서
  SQL을 생성하며, 이 단계에서 MySQL에 재접속하지 않습니다
- **JSON 경로(`$.columns.이름`)를 쓰지 않는 방식**입니다. 경로 방식(`JSON_SET`)은 컬럼 이름이 `-`로 시작하거나 역슬래시가 들어 있으면 오류가 났기 때문에 `JSON_MERGE_PATCH`로 바꿨습니다.
- 필요한 JSON 함수는 `JSON_MERGE_PATCH`, `JSON_CONTAINS`, `JSON_LENGTH`입니다. `JSON_MERGE_PATCH`는 MySQL 공식 5.7.22부터 지원이지만, **5.7.12(Aurora)에서도 동작하는 것을 실서버로 확인**했습니다(기준은 버전 번호가 아니라 함수 지원 여부). MariaDB도 지원합니다.
- 생성된 SQL 맨 앞에는 `SET NAMES utf8mb4;`와 `SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');`가 들어 있습니다(문자셋과 역슬래시 이스케이프를 서버 설정과 무관하게 일관되게 하기 위함). 이 두 줄 외의 `SET`은 안전장치가 허용하지 않습니다.

**MySQL 접속/조회에 쓰이는 정보**
- 테이블/뷰: `information_schema.TABLES`(`TABLE_TYPE`으로 구분), `information_schema.COLUMNS`
- 프로시저: `information_schema.ROUTINES`, `information_schema.PARAMETERS`
- 뷰의 "구조 요약(참고용)": `information_schema.VIEW_TABLE_USAGE`(참조 테이블, MySQL 8.0+),
  `information_schema.VIEWS.VIEW_DEFINITION`(정의 텍스트) — 로직 자체는 SQL Server와
  100% 동일한 코드(`build_view_summary`)를 재사용함

**주의: 한글 등 비-ASCII 텍스트를 생성된 SQL로 반영할 때**
생성된 `.sql` 파일을 `mysql` 커맨드라인 클라이언트로 직접 실행하는 경우, 클라이언트가
UTF-8이 아닌 다른 문자셋(로케일 설정에 따라 다름)으로 접속하면 한글이 깨질 수 있습니다.
`mysql --default-character-set=utf8mb4 데이터베이스명 < 파일.sql` 형태로 문자셋을
명시하고 실행하는 것을 권장합니다.

**알려진 한계: 테이블/컬럼명을 바꾸면(RENAME) 설명이 고아가 됩니다**
MS SQL Server는 `MS_Description`이 컬럼의 내부 ID(`column_id`)에 매달려 저장되므로
`sp_rename` 후에도 설명이 그대로 따라갑니다. 반면 MySQL의 `Schema_Description`은
이름(문자열)으로 매칭하므로, 컬럼/테이블/뷰/프로시저 이름을 바꾸면 예전 이름으로
저장된 설명은 새 이름에서 더 이상 보이지 않습니다 (DB에는 남아있지만 고아가 됨).
바로 아래 "고아 데이터 정리" 기능으로 이런 고아를 찾아서 정리할 수 있습니다.

**고아 데이터 정리 (MySQL 전용)**

(MS SQL Server는 이 기능이 필요 없습니다 — `MS_Description`은 컬럼/테이블 자체에 매달린
진짜 메타데이터라서, 컬럼이나 테이블을 DROP하면 SQL Server가 관련 Extended Property도
자동으로 같이 지웁니다. 고아가 생길 수 있는 구조 자체가 아닙니다.)

"명세서 생성"을 MySQL로 실행할 때마다, 패턴과 무관하게 **실제 DB에 존재하는 전체
테이블/뷰/프로시저(및 그 컬럼/파라미터) 목록**과 `Schema_Description`에 저장된 내용을
자동으로 비교합니다. 실제로 이름이 바뀌었거나 삭제된 테이블/뷰/프로시저/컬럼/파라미터가
있으면:

- `{System}_{데이터베이스}_orphan_cleanup.sql` — 정리용 SQL이 생성됨 (실행 때마다 그 시점
  기준으로 덮어써짐). 객체 자체가 없어졌으면 `DELETE`로 행 전체 제거, 컬럼/파라미터 하나만
  없어졌으면 `JSON_MERGE_PATCH`의 NULL 패치로 그 항목만 제거하고 나머지 설명은 보존
- `del_log.txt` — 몇 시(타임스탬프)에 어떤 객체/항목이 고아로 발견됐는지 **계속 누적
  기록**되는 이력 파일 (정리 SQL과 달리 매번 덮어쓰지 않고 append됨)

이 정리 SQL도 다른 모든 반영 SQL과 마찬가지로 **생성만 하고 자동 실행하지 않습니다.**
반드시 직접 검토 후 실행하세요 (삭제는 되돌릴 수 없습니다). **설명 고아**는 "설명 없는 항목만" /
"전체" 생성 범위 여부와 무관하게 항상 검사됩니다.

**FK 고아**(`object_type='FK'` 행)는 **전체 생성**일 때만 검사합니다(`FK(제외)`인 "설명 없는 항목만" 실행은 FK를 건드리지 않음). 같은 정리 SQL 파일과 `del_log.txt`에 함께 담깁니다.
- **자식 테이블이 실제 DB에 없는** FK 행 → 그 행 삭제
- **자식 컬럼이 그 테이블에 더 이상 없는** FK 키 → 그 키만 제거(비면 행도 삭제). 컬럼 이름은 대소문자를 구분하지 않고 비교
- **부모 쪽이 사라진 FK는 고아가 아닙니다**(자식은 살아 있고, "FK 참조 확인" 경고의 대상)
- 이번 실행의 테이블/뷰 패턴에 걸리지 않아 문서에 안 나왔을 뿐 **DB에는 있는 테이블과 뷰의 FK는 고아로 판정하지 않습니다**(실제 DB의 전체 테이블과 뷰 목록 기준)
- 모든 `UPDATE`/`DELETE`에는 `WHERE`가 있고, FK 행(`object_type='FK'`)과 설명 행은 서로 영향을 주지 않음

## config.ini 형식

서버 비교 도구(Schema Diff)의 `config.ini`와 **같은 형식**이라 한 파일을 함께 읽어도 키가 겹치지 않습니다.
```ini
[spec_export]          ; 이 도구 전용 설정
dbms: mssql
system_name: Golfzon Live Service
reflect_input_file: Golfzon_Live_Description.xlsx
style_template_file: style_template.xlsx
erwin_template_file: erwin_template.xlsx
del_log_file: del_log.txt
fk_log_file: fk_log.txt
error_log_file: error_log.txt
mssql_schema: dbo
erwin_view_pk: log_play_hole=ph_code

[mssql]                ; DB 종류별 기본값 (서버 비교 도구와 공유하는 키)
catalog: GOLFZON_DB,V25_TOURNAMENT,HOLELOG
table_include:
table_exclude:_*
proc_include:sp_*
proc_exclude:_*
view_include:
view_exclude:
table_type_include:
table_type_exclude:

[mysql]
catalog:
...
```
(위 `;` 뒤의 설명은 이 문서용입니다. 실제 파일에서는 **주석을 줄 맨 앞에만** 쓰세요. 줄 끝에 쓴 주석은 값의 일부로 읽히고, 시작할 때 경고로 알려줍니다.)

| 키 | 섹션 | 의미 | 기본값 |
|---|---|---|---|
| `dbms` | `[spec_export]` | "DB 종류 선택" 프롬프트의 기본값(`mssql`/`mysql`, 잘못된 값이면 `mssql`) | `mssql` |
| `system_name` | `[spec_export]` | System 이름 프롬프트의 기본값(결과 파일 이름에 쓰임) | `Golfzon Live Service` |
| `reflect_input_file` | `[spec_export]` | 3번 메뉴에서 엔터만 쳤을 때 읽는 엑셀 파일 | `Golfzon_Live_Description.xlsx` |
| `style_template_file` | `[spec_export]` | 명세서 서식 원본 파일 | `style_template.xlsx` |
| `erwin_template_file` | `[spec_export]` | 5번 메뉴가 읽는 ERwin 빈 양식 파일 | `erwin_template.xlsx` |
| `del_log_file` | `[spec_export]` | MySQL 고아 발견 이력(누적) | `del_log.txt` |
| `fk_log_file` | `[spec_export]` | FK 검사/삭제/초기화 이력(누적) | `fk_log.txt` |
| `error_log_file` | `[spec_export]` | 오류 로그(누적, 5MB를 넘으면 `error_log.old.txt`로 바뀌고 새로 시작) | `error_log.txt` |
| `mssql_schema` | `[spec_export]` | MS SQL 반영 SQL이 가정하는 스키마 | `dbo` |
| `erwin_view_pk` | `[spec_export]` | 5번 메뉴: 뷰가 FK의 부모일 때 모델용 엔티티의 PK 컬럼. 형식 `뷰이름=컬럼`(여러 개는 쉼표, 같은 뷰를 여러 번 쓰면 복합 PK). 적지 않은 뷰는 FK가 참조하는 첫 컬럼 | 비어 있음 |
| `catalog` | `[mssql]`/`[mysql]` | 카탈로그(DB) 이름 목록(콤마) | 비어 있으면 실행 때 직접 입력 |
| `table_include`/`table_exclude`, `proc_*`, `view_*` | `[mssql]`/`[mysql]` | 포함/제외 패턴(콤마, `%`/`*`/`?`) | 비어 있으면 전체 대상 / 제외 없음 |
| `table_type_include`/`table_type_exclude` | `[mssql]` | 사용자 지정 테이블 형식 포함/제외 패턴(MS SQL 전용, `[mysql]`에 있어도 쓰지 않고 경고도 없음) | 비어 있으면 전체 대상 |

- **예전 형식(섹션 없이 `key: value`만 있는 `config.ini`)도 그대로 읽힙니다**(섹션 앞의 평면 키를 폴백으로 읽음). 기존 사용자의 `config.ini`는 바꾸지 않아도 같은 값으로 동작합니다.
- 파일이 없거나 특정 키가 없으면 그 항목은 "전체 대상"(빈 값)이거나 기본값으로 처리됩니다.
- 여기 적어둔 값은 실행 시 프롬프트의 기본값으로만 쓰이고, 실행 중 다른 값을 입력하면 그 값이 우선합니다.
- 시작할 때 경고하고 **기본값으로 되돌리는** 값: `mssql_schema`가 영문/숫자/`_` 128자 이내가 아님. `erwin_view_pk`의 `뷰이름=컬럼` 형식이 아닌 항목은 알리고 그 항목만 건너뜁니다.
- 경고만 하는 값: 알 수 없는 키(오타, 또는 도구 전용 키를 `[mssql]`/`[mysql]`에 쓴 경우), 줄 끝 주석
- **고정값(config.ini로 바꿀 수 없음)**: MySQL 관리 테이블 이름(`Schema_Description`), FK 확장 속성 이름(`FK_Ref`), FK 칸의 구분 문자(`:`, `.`, `,`), 논리명의 저장 이름(`Logical_Name`, `logical_name`, `Logical Name` 열). DB와 명세서에 **저장되는 표기 규칙**이라 바꾸면 이미 저장한 값을 읽을 수 없게 되기 때문입니다. 예전 `config.ini`에 `mysql_meta_table`, `fk_property_name`, `fk_relation_sep`, `fk_ref_sep`, `fk_multi_sep`가 남아 있어도 오류 없이 **무시**하고 "더 이상 사용하지 않는 키" 안내만 보여 줍니다(`[spec_export]` 안에 있을 때. 섹션이 없는 예전 평면 형식은 안내 없이 무시). 지워도 됩니다.

## 확인/조정이 필요할 수 있는 부분

- **ODBC 드라이버**: 18/17 자동 탐지 (18 우선). 사내 VDI에 둘 다 없는 특이 버전이면 오류 메시지로 설치된 드라이버 목록을 보여줌 (MS SQL Server 모드에서만 해당, MySQL은 `pymysql`로 접속하므로 ODBC 드라이버 불필요)
- **Encrypt 옵션**: Driver 18은 기본적으로 암호화 연결을 강제하는데, 사내망에 인증서가 없으면 연결 실패할 수 있어 `Encrypt=optional`로 완화해둠. 이래도 실패하면 `TrustServerCertificate=yes` 추가 필요할 수 있음
- **화이트리스트/백신**: 서명 안 된 exe라 VDI 정책상 차단될 수 있음 - IT 부서 사전 확인 권장
- **MySQL 사용자 권한**: `Schema_Description` 테이블을 생성/조회/갱신/삭제할 수 있는 권한(최소 해당 DB에 대한 `CREATE`, `SELECT`, `INSERT`, `UPDATE`, `DELETE`)이 필요함 (삭제는 FK 삭제/초기화/고아 정리 SQL을 실행할 때)
- **MS SQL 사용자 권한**: 확장 속성을 추가/갱신/삭제하려면 일반적으로 대상 객체에 대한 `ALTER` 권한이 필요합니다(SQL Server 규칙이며, 이 도구가 확인하는 것이 아니라 사용자 계정의 권한 문제). 점검 스크립트는 테이블과 임시 형식을 만들고 지우므로 그 권한도 필요합니다
- **대상 객체 범위**: 현재 테이블(`sys.tables`), 프로시저(`sys.procedures`), 뷰(`sys.views`)까지 지원. 함수(Function)는 아직 포함 안 됨 - 필요하면 추가 가능
- **길이(Length) 표기**: nvarchar/nchar는 실제 문자수(byte/2), varchar/char는 그대로, decimal/numeric은 `precision,scale` 형식
- **DB별 로그인 권한**: 같은 서버 안에서도 카탈로그마다 별도 User 매핑이 필요할 수 있음 (18456/4060 에러가 나면 해당 DB에 `CREATE USER ... FOR LOGIN ...` 및 최소 `VIEW DEFINITION` 권한 필요)
- **설명 텍스트 최대 길이**: `sql_variant`(MS_Description의 실제 저장 타입) 특성상 문자 데이터는 최대 4,000자까지만 저장 가능 (그 이상은 애초에 DB에 등록이 안 되므로 이 도구가 별도로 잘라내는 게 아님)
- **MS SQL 스키마**: 반영 SQL은 `mssql_schema` 한 값(기본 `dbo`)을 가정함. 엑셀에 스키마 정보가 없어서이고, 같은 이름의 테이블이 여러 스키마에 있으면 구분하지 못함. (메뉴 4와 사용자 지정 테이블 형식 컬럼 읽기는 실제 스키마를 사용)
- **결과 엑셀 저장**: 2번 메뉴는 `{System}_{연도}[_missing].xlsx`를 같은 이름이면 **덮어쓰며**, 그 파일이 Excel에서 열려 있으면 `PermissionError`로 중단됩니다(기준본부터 있던 동작이고 예외 처리가 없음). 열려 있는 파일을 닫고 다시 실행하세요.
- **뷰 구조 요약의 한계**: JOIN/WHERE/GROUP BY 등 존재 여부는 텍스트 키워드 매칭이라, 주석이나 문자열 리터럴 안의 같은 단어에 오탐할 가능성이 있음 — 정식 Description이 아닌 참고 정보로만 활용할 것

## 검증 현황 (어디서 무엇을 확인했는가)

**실제 서버에서 확인한 것** (서버 점검 스크립트 실행 결과)

| 서버 | 확인 내용 |
|---|---|
| MySQL 8.0.40 (`utf8mb4`) | 설명/FK 저장, 갱신, 멱등, 조건부 삭제, 빈 행 정리, FK 고아 정리, FK 초기화, 구조 불변, 한글 이름 — 전부 통과 |
| Aurora MySQL 5.7.12 (서버/DB 기본 문자셋 `latin1`, 관리 테이블은 `utf8mb4`) | 위와 같은 항목 전부 통과 (`JSON_MERGE_PATCH`가 공식 지원 버전 이전인 5.7.12에서 동작) |
| SQL Server 2022 Standard 16.0.4165.4 (DB 콜레이션 `Korean_Wansung_CI_AS`) | 설명/FK 저장, 갱신, 멱등, 공존, 특수한 컬럼 이름, 386자 값, 추출 쿼리(FK, 참조 확인, 초기화 조회, 형식), 조건부 삭제, 초기화, 사용자 지정 테이블 형식(형식 자체, 컬럼 설명, 읽기), 물리 FK 0개, 정의 불변, 정리 완료 — 30개 점검 전부 통과 |

**개발 환경에서만 확인한 것** (SQL Server가 없는 개발 환경)
- MariaDB로 MySQL 쪽 전 기능을 실제 실행해서 확인했고, 설명/FK가 입력과 똑같이 저장되는지, 반영 SQL을 다시 반영해도 DB가 바뀌지 않는지(문서 → DB → 추출 → 문서 → DB 왕복)를 무작위 입력으로도 확인했습니다.
- MS SQL 쪽은 도구가 만든 SQL을 해석하는 **가짜 서버**로 파이썬 흐름을 확인했고, **쿼리의 `WHERE`/`JOIN` 의미는 개발 환경에서 확인할 수 없어** 점검 스크립트가 SQL Server에서 직접 확인하는 방식으로 보완했습니다(위 표).
- 도구를 일부러 망가뜨려서 시험이 그것을 잡는지 확인하는 방식으로 시험의 보증 범위를 측정했습니다.

**이번 변경(논리명, ERwin 5번 메뉴, 오류 로그, config 정리)에서 서버에서 확인하지 못한 것** — 위 표의 서버 확인은 **이번 변경 이전 버전**의 점검 결과입니다.
- 서버 점검 스크립트에 **논리명 점검 항목을 새로 넣었지만 아직 어느 서버에서도 실행하지 못했습니다.** MySQL 점검(33개)은 이 개발 환경의 MariaDB에서 **전부 PASS**였으나 MySQL 8.0 / Aurora 5.7에서는 새로 돌려 봐야 합니다. MS SQL 점검은 새 5개 항목(`3L-a`~`3L-e`)이 SQL Server에서 실행된 적이 없고, 개발 환경에서는 SQL 의미를 흉내 내는 시뮬레이터로 기대값만 대조했습니다(시뮬레이터가 점검의 기대값 오류 1건을 잡아 고쳤음). 특히 **테이블 단위 `sp_dropextendedproperty`(레벨2 없는 삭제)와 `COLLATE` 비교**는 SQL Server의 실제 동작을 직접 확인하지 못했습니다.
- ERwin 5번 메뉴가 만든 파일을 ERwin에서 직접 가져와 보지 못했습니다(위 5번 메뉴 절 참고).
- 오류 로그의 접속 진단은 실제 MariaDB(1045, 1049, 닫힌 포트)와 가짜 ODBC 드라이버로 확인했고, 실제 SQL Server 접속 실패(드라이버 오류 문구, 방화벽, Windows 통합 인증)는 확인하지 못했습니다.

**확인하지 못한 것**
- AWS RDS SQL Server(Enterprise) 등 위 표에 없는 SQL Server 버전/에디션, MySQL 8.0.42
- **exe 빌드와 실행**: 개발 환경이 Windows가 아니라 PyInstaller 빌드를 해 보지 못했습니다. 소스(`schema_export.py`)는 컴파일/정적 분석을 통과했고, 새 의존성은 없습니다(`openpyxl.utils`는 `openpyxl`에 포함). 처음 빌드한 exe는 `2번`/`3번`/`4번`을 한 번씩 실행해 보세요.
- 점검 스크립트가 확인하지 못하는 부분: MySQL 점검은 "도구가 만든 SQL이 서버에서 실행되는가"만 보며, 어떤 항목이 고아/삭제 대상인지 판정하는 도구 내부 로직은 개발 환경의 시험이 확인합니다.

## 기준본(이 변경 이전)과 달라진 동작

기준본과 정상 입력에서 결과가 같은지는 같은 입력으로 직접 실행해서 비교했습니다(MS SQL 반영 SQL은 무작위 600건에서 안내 주석 문구를 제외하고 동일, MySQL 반영 결과의 저장 행과 추출 엑셀의 기존 8개 열도 동일). 다음은 **의도적으로 달라진 것**입니다.

| 항목 | 기준본 | 지금 |
|---|---|---|
| 줄바꿈/따옴표/역슬래시/탭이 든 설명의 MySQL 저장 | 일부가 `ERROR 4025`(JSON 형식 오류)로 저장되지 않음 | 모두 입력과 똑같이 저장됨 |
| 컬럼 이름이 `-`로 시작하거나 역슬래시가 든 경우 | JSON 경로 방식이라 오류 | 경로를 쓰지 않는 `JSON_MERGE_PATCH`로 정상 |
| 생성된 SQL 안전 검사 | 없음 | 파일을 쓰기 전에 안전장치가 검사해서 위반이면 파일을 만들지 않음 |
| MS SQL 반영 SQL의 스키마 | `dbo` 고정 | `config.ini`의 `mssql_schema`(기본 `dbo`) |
| `config.ini` | 평면 `key: value` | `[spec_export]`/`[mssql]`/`[mysql]` (예전 형식도 그대로 읽힘) |
| 패턴의 `?` | 글자 그대로 | **임의의 한 글자** (서버 비교 도구와 같은 규칙) |
| 메뉴 | 1(명세서 생성), 2(반영) | 1(설명 수정), 2(명세서 생성), 3(반영), 4(FK 초기화). 기본 선택(엔터)은 2(명세서 생성)로 기존 동작과 같음 |
| MS SQL 2번 메뉴 프롬프트 | 패턴 6개 | 패턴 6개 + 사용자 지정 테이블 형식 패턴 2개(엔터로 넘기면 전체 대상) |
| 2번 메뉴가 묻는 내용 표시 | `dbms`, `catalog`... 순서로 표시 | `system_name`, `catalog`... 순서로 표시하고 MS SQL은 `table_type_*` 두 줄 추가 |
| MySQL 관리 테이블 | 문자셋 지정 없음, `TABLE`/`VIEW`/`PROCEDURE` 행 | `DEFAULT CHARSET=utf8mb4`, `FK` 행 추가 |
| FK 열 | 항상 공란 | 저장된 논리 FK를 채움(머리글 `FK`/`FK(제외)`), 전체 생성 문서에 숨김 스냅샷 열 |
| 명세서 열 | A~I | J열 `Logical Name`, 숨김 K열 `Logical_Snapshot` 추가(전체 생성 문서만). 기존 열 위치와 논리명이 없는 예전 문서의 처리는 그대로 |
| 메뉴 | 1~4 | 5(ERwin 등록용 엑셀 추출) 추가. 기본 선택(엔터)은 그대로 2 |
| `config.ini` 키 | 12개 | 5개(`mysql_meta_table`, `fk_property_name`, `fk_relation_sep`, `fk_ref_sep`, `fk_multi_sep`)는 **고정값**이 되어 바꿀 수 없음(옛 값이 남아 있으면 무시하고 안내). 새 키 `erwin_template_file`, `erwin_view_pk`, `error_log_file` |
| DB 접속 | 시간 제한 없음 | 15초 시간 제한 |
| 모든 카탈로그 접속 실패 | `At least one sheet must be visible`(영문 예외) | 이유를 알리고 엑셀을 만들지 않고 종료 |
| 오류 | 화면에만 표시 | `error_log.txt`에 단계별로 자세히 기록 |
| 안전장치 | `MS_Description`, `FK_Ref` 속성만(삭제는 `FK_Ref`만) | `Logical_Name` 속성의 추가/갱신/삭제도 허용 |

**기준본의 `config.ini`와 기존 사용 방법은 그대로 동작합니다.** 위 차이 중 사용자가 별도 조치를 해야 하는 것은 (1) 이름에 `?`가 실제로 들어간 객체를 패턴으로 고르던 경우, (2) 이미 latin1로 만들어진 `Schema_Description` 테이블이 있는 MySQL(`ALTER TABLE ... CONVERT TO CHARACTER SET utf8mb4`) 정도입니다.

## 서버 점검 스크립트 (`서버점검/`)

새 버전을 처음 쓰는 서버에서 "도구가 만드는 SQL이 이 서버에서 의도대로 동작하는지" 확인하는 SQL입니다. **선택 사항이며, exe 빌드와 사용에는 필요 없습니다.**

| 파일 | 대상 | 만드는 것 | 기대 결과 |
|---|---|---|---|
| `서버점검/mssql_smoke_test.sql` | SQL Server (대상 카탈로그는 `DBArt`로 정해져 있음) | `DBArt` 안에 테스트 테이블 2개 + 임시 사용자 지정 테이블 형식 1개 + **임시 뷰 1개**(파일 안에 정해진 무작위 이름) | `PASS 48`, FAIL 없음(이전 43개 + 논리명 5개 `3L-a`~`3L-e`. **새 5개는 SQL Server에서 아직 실행하지 못함**) (기존 35개 + 뷰 컬럼 FK 점검 8개 `3x`~`3ae`) |
| `서버점검/mysql_smoke_test.sql` | MySQL 5.7+/MariaDB | 임시 데이터베이스 `zz_spec_export_smoke_xxxxxx` 1개 | 한글 구역 이전 `PASS 31`, 전체 `PASS 33`, FAIL 없음(이전 25/27 + 논리명 6개 `4o`~`4r`. 개발 환경의 MariaDB에서 전부 PASS, **MySQL 8.0 / Aurora 5.7에서는 아직 실행하지 못함**) |

- **뷰 점검(`3x`~`3ae`)**: 테스트 자식 테이블의 컬럼 2개만 고르는 단순한 임시 뷰를 만들어, 도구가 만든 SQL로 뷰 컬럼에 FK(`FK_Ref`)를 `VIEW` + `COLUMN` 수준으로 저장/재실행(멱등)/갱신/조건부 삭제하고, 도구가 2번·4번 메뉴에서 보내는 읽기 쿼리가 뷰를 읽는지 확인합니다. 뷰 설명과 테이블의 FK/설명은 건드리지 않는지도 봅니다. 점검이 끝나면 뷰를 지웁니다(뷰 생성은 `DB_NAME() = DBArt` 조건 안에서만).
- **이전 버전 점검 결과와의 관계**: 이전 배포본의 항목(MS SQL 43개, MySQL 25개)은 이름까지 모두 그대로 들어 있고, 새로 늘어난 것은 논리명 점검뿐입니다(MS SQL 5개, MySQL 6개). 점검 항목이 늘었으므로 이전에 서버에서 받은 `PASS 43`/`PASS 27`은 이 새 파일의 기대값(48/33)과 다릅니다.
- **논리명 점검**: 도구가 만든 SQL로 테이블/컬럼 논리명을 저장, 갱신, 멱등 재실행, 조건부 삭제(병적인 이름 `a]b`, `it's`, `-a`, 역슬래시 포함), 고아 정리(MySQL)하고, MS SQL은 도구의 읽기 쿼리(`MSSQL_LOGICAL_READ_SQL`)를 그대로 실행해 테이블 단위와 컬럼 단위가 구분되어 읽히는지 확인합니다.
- 파일 **전체를 한 번 실행**하면 만들고, 점검하고, 스스로 지웁니다(점검 결과는 임시 테이블에만 담음). 중간에 멈추면 파일 머리말의 한 줄(또는 파일을 다시 실행)로 정리됩니다.
- 다른 카탈로그에서 돌리려면 파일 안의 `DBArt`(SQL Server)를 바꿔야 합니다(`USE [DBArt]`와 이름 확인 조건). 이 압축파일에는 점검 SQL을 새로 만드는 생성기가 들어 있지 않습니다.
- 이 스크립트는 SQL Server의 `GO` 구분자를 지원하는 클라이언트(SSMS, Azure Data Studio, sqlcmd)에서 실행합니다.

## 테스트 방법 (실제 DB 없이 서식만 확인하고 싶을 때)

`schema_export.py`는 기본적으로 DB 연결을 전제로 하므로, 서식만 확인하고 싶으면
`write_table_block`/`write_proc_block`/`write_view_block` 함수를 더미 데이터로 직접
호출해서 테스트 가능합니다. `build_view_summary(definition_text, referenced_objects)`
함수는 DB 연결 없이 텍스트만으로 동작하므로, 구조 요약 로직만 따로 단위 테스트하기도 쉽습니다.
개발 중에 쓴 자동 시험(약 1,860개 검증, 25개 묶음)은 이 압축파일에 포함하지 않았습니다(사용에 필요 없어서).
