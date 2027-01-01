-- ============================================================================
-- MySQL 5.7 / 8.0 (Aurora · RDS) 실서버 점검 스크립트 - 자동 생성
-- 목적: 도구가 만드는 SQL(설명 반영, FK 저장, 고아 정리)이 이 서버에서 의도대로 동작하는지 확인
-- 개발 환경의 검증은 MariaDB에서 했기 때문에, 실제 대상(MySQL 8.0.42, Aurora MySQL 5.7.12)에서 한 번씩 확인하기 위한 용도입니다.
-- 서버마다 한 번씩 실행해서 결과를 확인해 주세요.
--
-- 사용법: 이 파일 전체를 한 번 실행하면 끝입니다.
--   * 점검용 임시 DB(zz_spec_export_smoke_7c665f)를 직접 만들고, 점검한 뒤, 스스로 지웁니다. 미리 만들거나 나중에 지울 필요가 없습니다.
--   * 맨 끝의 결과가 전부 PASS 인지 확인하세요. FAIL이 있으면 그 줄의 이름과 '환경 정보' 줄을 알려주세요.
--   * 필요 권한: CREATE / DROP DATABASE. 권한이 없으면 오류만 나고 아무것도 바뀌지 않습니다.
--   * 지우는 대상은 아래 이름 하나뿐입니다 (무작위 6자리가 붙은 이름이라 기존 DB와 겹치지 않습니다):
--         zz_spec_export_smoke_7c665f
--   * 중간에 오류로 멈춰서 정리 문장까지 못 갔다면, 아래 한 줄을 실행하면 깨끗해집니다 (다시 이 파일을 실행해도 맨 앞에서 먼저 지웁니다):
--         DROP DATABASE IF EXISTS zz_spec_export_smoke_7c665f;
-- 범위: 이 파일은 '도구가 만든 SQL이 이 서버에서 의도대로 실행되는지'(문법, JSON 함수, 문자셋)를 확인합니다. 어떤 항목이 고아/삭제 대상인지를
--       판정하는 도구 안의 로직은 이 파일의 확인 대상이 아닙니다(그 부분은 개발 환경의 별도 시험이 확인합니다).
-- 필요 조건: JSON_MERGE_PATCH, JSON_CONTAINS, JSON_LENGTH를 지원하는 MySQL 5.7 이상 / MariaDB
-- 안전: 이 파일의 모든 문장은 임시 DB 이름(zz_spec_export_smoke_7c665f.)까지 포함해서 씁니다. 클라이언트에서 다른 DB가 선택되어 있어도
--       실제 업무 DB의 테이블을 만들거나 지우지 않습니다. (임시 DB를 못 만들면 이후 문장은 오류만 나고 아무것도 바뀌지 않습니다.)
--       점검용 관리 테이블 이름은 실제 이름(Schema_Description)과 겹치지 않게 zz_smoke_meta 를 씁니다.
-- ============================================================================
SET NAMES utf8mb4;
-- 점검용 임시 DB 준비 (이 이름 하나만 다룹니다. 기본 문자셋은 서버 기본값을 그대로 씁니다)
DROP DATABASE IF EXISTS zz_spec_export_smoke_7c665f;
CREATE DATABASE zz_spec_export_smoke_7c665f;
USE `zz_spec_export_smoke_7c665f`;

CREATE TABLE zz_spec_export_smoke_7c665f.smoke_result (name VARCHAR(200), status VARCHAR(10)) DEFAULT CHARSET=utf8mb4;   -- 점검 도구 자체가 서버 기본 문자셋에 영향받지 않게 명시
CREATE TABLE zz_spec_export_smoke_7c665f.smoke_parent (id INT AUTO_INCREMENT PRIMARY KEY COMMENT '네이티브 컬럼 코멘트', name VARCHAR(50) NOT NULL DEFAULT 'x') COMMENT='네이티브 테이블 코멘트';

-- ===== [1] 설명 반영: 신규 삽입 (여러 줄, 역슬래시, 따옴표, 이모지) =====
-- zz_spec_export_smoke_7c665f 설명(Description) 반영 SQL (MySQL) - 자동 생성
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않으며,
-- 별도 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta(JSON)에만 기록합니다.
-- JSON_MERGE_PATCH로 해당 항목만 부분 갱신되어, 이미 저장된 다른 설명은 보존됩니다. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

-- TABLE: t_desc
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_desc', '{"tbl_desc": "목적: 조회\\n입력: @id\\n경로 C:\\\\temp\\\\ 끝\\\\ ''q'' \\"dq\\" 😀", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "plain"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', '목적: 조회\n입력: @id\n경로 C:\\temp\\ 끝\\ ''q'' "dq" 😀', 'columns', JSON_OBJECT('c1', '컬럼 설명\n두 번째 줄', 'c2', 'plain')));
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '1. 신규 삽입: 특수문자 설명이 그대로 저장', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "목적: 조회\\n입력: @id\\n경로 C:\\\\temp\\\\ 끝\\\\ ''q'' \\"dq\\" 😀", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "plain"}}') AND JSON_CONTAINS('{"tbl_desc": "목적: 조회\\n입력: @id\\n경로 C:\\\\temp\\\\ 끝\\\\ ''q'' \\"dq\\" 😀", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "plain"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
-- ===== [2] 설명 반영: 갱신 (기존 컬럼 보존, '-a' '\' 따옴표 같은 이름) =====
-- zz_spec_export_smoke_7c665f 설명(Description) 반영 SQL (MySQL) - 자동 생성
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않으며,
-- 별도 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta(JSON)에만 기록합니다.
-- JSON_MERGE_PATCH로 해당 항목만 부분 갱신되어, 이미 저장된 다른 설명은 보존됩니다. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

-- TABLE: t_desc
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_desc', '{"tbl_desc": "갱신", "columns": {"c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', '갱신', 'columns', JSON_OBJECT('c2', '수정', '-a', 'dash', CONVERT(0x5c USING utf8mb4), 'backslash', 'a"b', 'quote', '-1', 'neg', 'x y', 'space')));
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '2. 갱신: 새 값 반영 + 기존 컬럼 보존 + 특수한 이름 키', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "갱신", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}') AND JSON_CONTAINS('{"tbl_desc": "갱신", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
-- ----- 같은 스크립트 재실행(멱등) -----
-- zz_spec_export_smoke_7c665f 설명(Description) 반영 SQL (MySQL) - 자동 생성
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않으며,
-- 별도 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta(JSON)에만 기록합니다.
-- JSON_MERGE_PATCH로 해당 항목만 부분 갱신되어, 이미 저장된 다른 설명은 보존됩니다. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

-- TABLE: t_desc
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_desc', '{"tbl_desc": "갱신", "columns": {"c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', '갱신', 'columns', JSON_OBJECT('c2', '수정', '-a', 'dash', CONVERT(0x5c USING utf8mb4), 'backslash', 'a"b', 'quote', '-1', 'neg', 'x y', 'space')));
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '2b. 멱등: 같은 갱신을 다시 실행해도 결과 동일', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "갱신", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}') AND JSON_CONTAINS('{"tbl_desc": "갱신", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
-- ===== [3] FK 저장 (FK 행, 설명 행과 별개) =====
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 't_fk', '{"fks": {"order_id": "FK_OI:orders.order_id", "order_seq": "FK_OI:orders.order_seq"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('order_id', 'FK_OI:orders.order_id', 'order_seq', 'FK_OI:orders.order_seq')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '3a. FK 신규 저장(복합 FK)', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"order_id": "FK_OI:orders.order_id", "order_seq": "FK_OI:orders.order_seq"}}') AND JSON_CONTAINS('{"fks": {"order_id": "FK_OI:orders.order_id", "order_seq": "FK_OI:orders.order_seq"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_fk';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 't_fk', '{"fks": {"-x": "p.c", "order_id": "FK_OI2:orders.id", "a\\\\b": "q.d"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('-x', 'p.c', 'order_id', 'FK_OI2:orders.id', 'a\\b', 'q.d')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '3b. FK 갱신: 일부 컬럼만 변경/추가, 나머지 보존', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"order_id": "FK_OI2:orders.id", "order_seq": "FK_OI:orders.order_seq", "-x": "p.c", "a\\\\b": "q.d"}}') AND JSON_CONTAINS('{"fks": {"order_id": "FK_OI2:orders.id", "order_seq": "FK_OI:orders.order_seq", "-x": "p.c", "a\\\\b": "q.d"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_fk';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 't_desc', '{"fks": {"c1": "parent.id"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('c1', 'parent.id')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '3c. 같은 이름의 FK 행과 설명 행이 공존(설명 행 변화 없음)', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "갱신", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}') AND JSON_CONTAINS('{"tbl_desc": "갱신", "columns": {"c1": "컬럼 설명\\n두 번째 줄", "c2": "수정", "-a": "dash", "\\\\": "backslash", "a\\"b": "quote", "-1": "neg", "x y": "space"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '3d. FK 행 내용', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"c1": "parent.id"}}') AND JSON_CONTAINS('{"fks": {"c1": "parent.id"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_desc';
-- ===== [4] 고아 정리: 일부 키 삭제 + 객체 삭제 =====
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 'ghost', '{"tbl_desc": "고아", "columns": {}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', '고아'));

-- zz_spec_export_smoke_7c665f zz_spec_export_smoke_7c665f.zz_smoke_meta 고아 데이터 정리 SQL (자동 생성)
-- 실제 DB에 더 이상 존재하지 않는 테이블/뷰/프로시저(또는 컬럼/파라미터)에 대해
-- zz_spec_export_smoke_7c665f.zz_smoke_meta에만 남아있는 설명을 삭제/정리합니다.
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않습니다.
-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

-- 고아 객체(실제 DB에 더 이상 없음) 삭제: TABLE ghost
DELETE FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 'ghost';
-- 고아 항목(실제 컬럼/파라미터에 더 이상 없음) 제거: TABLE t_desc.c1
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('columns', JSON_OBJECT('c1', NULL))) WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
-- 고아 항목(실제 컬럼/파라미터에 더 이상 없음) 제거: TABLE t_desc.-a
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('columns', JSON_OBJECT('-a', NULL))) WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
-- 고아 항목(실제 컬럼/파라미터에 더 이상 없음) 제거: TABLE t_desc.\
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('columns', JSON_OBJECT(CONVERT(0x5c USING utf8mb4), NULL))) WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
-- 고아 항목(실제 컬럼/파라미터에 더 이상 없음) 제거: TABLE t_desc.-1
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('columns', JSON_OBJECT('-1', NULL))) WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4a. 고아 항목만 삭제(JSON_MERGE_PATCH null), 나머지 보존', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "갱신", "columns": {"c2": "수정", "a\\"b": "quote", "x y": "space"}}') AND JSON_CONTAINS('{"tbl_desc": "갱신", "columns": {"c2": "수정", "a\\"b": "quote", "x y": "space"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_desc';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4b. 고아 객체 행 삭제', IF(COUNT(*) = 0, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 'ghost';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4c. 설명 정리가 FK 행을 건드리지 않음', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"c1": "parent.id"}}') AND JSON_CONTAINS('{"fks": {"c1": "parent.id"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_desc';
-- ===== [4b] 칸을 비운 FK의 조건부 삭제 (JSON 경로 없이 JSON_CONTAINS로 현재 값 비교) - 도구가 만든 SQL =====
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 't_del', '{"fks": {"keep": "P:keep.id", "-a": "P:neg.id", "\\\\": "P:bs.id", "stale": "P:server_now.id", "gone": "P:gone.id"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('keep', 'P:keep.id', '-a', 'P:neg.id', CONVERT(0x5c USING utf8mb4), 'P:bs.id', 'stale', 'P:server_now.id', 'gone', 'P:gone.id')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT CONVERT(0x34622d302e20eca480ebb9843a20ec82adeca09c20ec8b9ced9798ec9aa920464b2035eab1b428ebb391eca081ec9db820ec9db4eba68420272d61272c20275c2720ed8faced95a829ec9db420eca080ec9ea5eb90a8 USING utf8mb4), IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"keep": "P:keep.id", "-a": "P:neg.id", "\\\\": "P:bs.id", "stale": "P:server_now.id", "gone": "P:gone.id"}}') AND JSON_CONTAINS('{"fks": {"keep": "P:keep.id", "-a": "P:neg.id", "\\\\": "P:bs.id", "stale": "P:server_now.id", "gone": "P:gone.id"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('-a', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT('-a', 'P:neg.id')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT(CONVERT(0x5c USING utf8mb4), NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT(CONVERT(0x5c USING utf8mb4), 'P:bs.id')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('stale', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT('stale', 'P:옛값.다름')));
DELETE FROM zz_spec_export_smoke_7c665f.zz_smoke_meta
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_LENGTH(description, '$.fks') = 0;

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT CONVERT(0x34642e20eca1b0eab1b4ebb68020ec82adeca09c3a20ed9884ec9eac20eab092ec9db420ec8aa4eb8385ec83b7eab3bc20eab099ec9d8020464b28272d61272c20275c2729eba78c20eca780ec9b8ceca780eab3a02c20eab092ec9db420eb8ba4eba5b820464b287374616c6529ec998020eb8298eba8b8eca780eb8a9420eab7b8eb8c80eba19c USING utf8mb4), IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"keep": "P:keep.id", "stale": "P:server_now.id", "gone": "P:gone.id"}}') AND JSON_CONTAINS('{"fks": {"keep": "P:keep.id", "stale": "P:server_now.id", "gone": "P:gone.id"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('-a', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT('-a', 'P:neg.id')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT(CONVERT(0x5c USING utf8mb4), NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT(CONVERT(0x5c USING utf8mb4), 'P:bs.id')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('stale', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT('stale', 'P:옛값.다름')));
DELETE FROM zz_spec_export_smoke_7c665f.zz_smoke_meta
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_LENGTH(description, '$.fks') = 0;

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4d2. 멱등: 같은 삭제를 다시 실행해도 결과 동일', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"keep": "P:keep.id", "stale": "P:server_now.id", "gone": "P:gone.id"}}') AND JSON_CONTAINS('{"fks": {"keep": "P:keep.id", "stale": "P:server_now.id", "gone": "P:gone.id"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('keep', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT('keep', 'P:keep.id')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('stale', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT('stale', 'P:server_now.id')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('gone', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT('gone', 'P:gone.id')));
DELETE FROM zz_spec_export_smoke_7c665f.zz_smoke_meta
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del'
  AND JSON_LENGTH(description, '$.fks') = 0;

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4e. 마지막 FK까지 지우면 빈 FK 행(JSON_LENGTH = 0)이 정리되어 행 자체가 사라짐', IF(COUNT(*) = 0, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_del';
-- ===== [4c] FK 고아 정리 - 자식 테이블/컬럼이 사라진 FK만 =====
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 'smoke_parent', '{"fks": {"id": "R:orph.ok", "nocol": "R:orph.gone"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('id', 'R:orph.ok', 'nocol', 'R:orph.gone')));
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 'ghost_fk_t', '{"fks": {"a": "R:orph.x"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('a', 'R:orph.x')));

-- zz_spec_export_smoke_7c665f zz_spec_export_smoke_7c665f.zz_smoke_meta 고아 데이터 정리 SQL (자동 생성)
-- 실제 DB에 더 이상 존재하지 않는 테이블/뷰/프로시저(또는 컬럼/파라미터)에 대해
-- zz_spec_export_smoke_7c665f.zz_smoke_meta에만 남아있는 설명을 삭제/정리합니다.
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않습니다.
-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

-- 고아 FK(자식 테이블이 실제 DB에 더 이상 없음) 삭제: ghost_fk_t
DELETE FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 'ghost_fk_t';
-- 고아 FK(자식 컬럼이 실제 테이블에 더 이상 없음) 제거: smoke_parent.nocol
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('nocol', NULL))) WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 'smoke_parent';
DELETE FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 'smoke_parent' AND JSON_LENGTH(description, '$.fks') = 0;
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4f. FK 고아 정리: 자식 컬럼이 없는 키(nocol)만 제거, 정상 FK(id)는 보존', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"id": "R:orph.ok"}}') AND JSON_CONTAINS('{"fks": {"id": "R:orph.ok"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 'smoke_parent';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4g. FK 고아 정리: 자식 테이블이 DB에 없는 FK 행(ghost_fk_t)이 삭제됨', IF(COUNT(*) = 0, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 'ghost_fk_t';
-- ===== [4d] 메뉴 3 FK 초기화 - 지정한 테이블의 FK 행만 =====
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 't_reset_a', '{"fks": {"c": "R:a.c"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('c', 'R:a.c')));
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', 't_reset_b', '{"fks": {"c": "R:b.c"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('c', 'R:b.c')));

-- zz_spec_export_smoke_7c665f 설명(Description) 반영 SQL (MySQL) - 자동 생성
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않으며,
-- 별도 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta(JSON)에만 기록합니다.
-- JSON_MERGE_PATCH로 해당 항목만 부분 갱신되어, 이미 저장된 다른 설명은 보존됩니다. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

-- TABLE: t_reset_a
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_reset_a', '{"tbl_desc": "초기화 설명", "columns": {"c": "컬럼 설명"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', '초기화 설명', 'columns', JSON_OBJECT('c', '컬럼 설명')));
-- zz_spec_export_smoke_7c665f 테이블/뷰 FK 초기화 SQL (자동 생성)
-- 조회된 테이블의 FK 정보(zz_spec_export_smoke_7c665f.zz_smoke_meta의 object_type='FK' 행)만 지웁니다. 업무 테이블, 설명 행은 건드리지 않습니다.
-- 이 파일을 만든 뒤 FK가 바뀌었더라도 그 시점의 값과 상관없이 지웁니다. 지우기 전 값은 아래 주석에 남겨 두었습니다.
-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

-- FK 초기화: t_reset_a.c (삭제 전 값: R:a.c)
DELETE FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_reset_a';

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4h. FK 초기화: 지정한 테이블(t_reset_a)의 FK 행이 삭제됨', IF(COUNT(*) = 0, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_reset_a';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4i. FK 초기화: 다른 테이블(t_reset_b)의 FK 행은 그대로', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"c": "R:b.c"}}') AND JSON_CONTAINS('{"fks": {"c": "R:b.c"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = 't_reset_b';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4j. FK 초기화: 같은 테이블의 설명 행은 그대로', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "초기화 설명", "columns": {"c": "컬럼 설명"}}') AND JSON_CONTAINS('{"tbl_desc": "초기화 설명", "columns": {"c": "컬럼 설명"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_reset_a';
-- ===== [4e] 메뉴 1 설명 수정 스크립트: 도구가 만든 스크립트에 설명을 채워 실행 (사용자 변수를 JSON_OBJECT에 넘기는 구문이 이 서버에서 되는지) =====
-- zz_spec_export_smoke_7c665f 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 "SET @DescriptionValue = '';" 에서 '' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 업무 테이블/뷰/프로시저는 건드리지 않고, 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta의 설명만 추가/수정합니다.
-- 이름이 실제 객체와 다르면 그 이름의 설명 행이 만들어집니다(2번 메뉴 명세서 생성의 고아 감지가 나중에 알려 줍니다). 실행 전 직접 검토하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

USE `zz_spec_export_smoke_7c665f`;

-- [1/1] 테이블: zz_spec_export_smoke_7c665f.t_edit
-- ★ 아래 SET 줄의 '' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개, 역슬래시는 \\ 두 개, 줄바꿈은 \n 으로 입력. 비워 두면 빈 설명이 저장됩니다)
-- ※ 설명이 역슬래시(\)로 끝나면 일부 클라이언트(Azure Data Studio 등)가 문장을 잘못 나눕니다. 그때는 CONCAT('경로', CHAR(92)) 처럼 끝의 역슬래시를 CHAR(92)로 이으세요.
SET @DescriptionValue = '수정 설명: 줄\n둘째 ''q'' \\ 역슬래시 한글';
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_edit', JSON_OBJECT())
ON DUPLICATE KEY UPDATE object_name = object_name;
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', @DescriptionValue))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_edit';

-- zz_spec_export_smoke_7c665f 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 "SET @DescriptionValue = '';" 에서 '' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 업무 테이블/뷰/프로시저는 건드리지 않고, 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta의 설명만 추가/수정합니다.
-- 이름이 실제 객체와 다르면 그 이름의 설명 행이 만들어집니다(2번 메뉴 명세서 생성의 고아 감지가 나중에 알려 줍니다). 실행 전 직접 검토하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

USE `zz_spec_export_smoke_7c665f`;

-- [1/2] 테이블 컬럼: zz_spec_export_smoke_7c665f.t_edit.a
-- ★ 아래 SET 줄의 '' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개, 역슬래시는 \\ 두 개, 줄바꿈은 \n 으로 입력. 비워 두면 빈 설명이 저장됩니다)
-- ※ 설명이 역슬래시(\)로 끝나면 일부 클라이언트(Azure Data Studio 등)가 문장을 잘못 나눕니다. 그때는 CONCAT('경로', CHAR(92)) 처럼 끝의 역슬래시를 CHAR(92)로 이으세요.
SET @DescriptionValue = 'A 컬럼 설명';
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_edit', JSON_OBJECT())
ON DUPLICATE KEY UPDATE object_name = object_name;
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('columns', JSON_OBJECT('a', @DescriptionValue)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_edit';

-- [2/2] 테이블 컬럼: zz_spec_export_smoke_7c665f.t_edit.-neg
-- ★ 아래 SET 줄의 '' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개, 역슬래시는 \\ 두 개, 줄바꿈은 \n 으로 입력. 비워 두면 빈 설명이 저장됩니다)
-- ※ 설명이 역슬래시(\)로 끝나면 일부 클라이언트(Azure Data Studio 등)가 문장을 잘못 나눕니다. 그때는 CONCAT('경로', CHAR(92)) 처럼 끝의 역슬래시를 CHAR(92)로 이으세요.
SET @DescriptionValue = '음수 이름 컬럼 설명';
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_edit', JSON_OBJECT())
ON DUPLICATE KEY UPDATE object_name = object_name;
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('columns', JSON_OBJECT('-neg', @DescriptionValue)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_edit';

-- zz_spec_export_smoke_7c665f 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 "SET @DescriptionValue = '';" 에서 '' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 업무 테이블/뷰/프로시저는 건드리지 않고, 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta의 설명만 추가/수정합니다.
-- 이름이 실제 객체와 다르면 그 이름의 설명 행이 만들어집니다(2번 메뉴 명세서 생성의 고아 감지가 나중에 알려 줍니다). 실행 전 직접 검토하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

USE `zz_spec_export_smoke_7c665f`;

-- [1/1] 뷰: zz_spec_export_smoke_7c665f.t_edit
-- ★ 아래 SET 줄의 '' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개, 역슬래시는 \\ 두 개, 줄바꿈은 \n 으로 입력. 비워 두면 빈 설명이 저장됩니다)
-- ※ 설명이 역슬래시(\)로 끝나면 일부 클라이언트(Azure Data Studio 등)가 문장을 잘못 나눕니다. 그때는 CONCAT('경로', CHAR(92)) 처럼 끝의 역슬래시를 CHAR(92)로 이으세요.
SET @DescriptionValue = '같은 이름의 뷰 설명';
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'VIEW', 't_edit', JSON_OBJECT())
ON DUPLICATE KEY UPDATE object_name = object_name;
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('view_desc', @DescriptionValue))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'VIEW' AND object_name = 't_edit';

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4k. 설명 수정(테이블): 채운 설명(줄바꿈, 작은따옴표, 역슬래시, 한글)이 JSON에 입력과 똑같이 저장됨 + 컬럼 설명은 같은 행에 합쳐짐(경로 없는 JSON_MERGE_PATCH)', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "수정 설명: 줄\\n둘째 ''q'' \\\\ 역슬래시 한글", "columns": {"a": "A 컬럼 설명", "-neg": "음수 이름 컬럼 설명"}}') AND JSON_CONTAINS('{"tbl_desc": "수정 설명: 줄\\n둘째 ''q'' \\\\ 역슬래시 한글", "columns": {"a": "A 컬럼 설명", "-neg": "음수 이름 컬럼 설명"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_edit';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4l. 설명 수정(뷰): 같은 이름의 뷰를 수정해도 같은 이름의 테이블 행은 그대로(object_type이 다른 행은 안 바뀜)', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"view_desc": "같은 이름의 뷰 설명"}') AND JSON_CONTAINS('{"view_desc": "같은 이름의 뷰 설명"}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'VIEW' AND object_name = 't_edit';
-- ===== [4e-2] 논리명: 설명과 같은 TABLE 행 JSON에 logical_name / logical_columns로 저장 - 도구가 만든 SQL =====
-- zz_spec_export_smoke_7c665f 설명(Description) 반영 SQL (MySQL) - 자동 생성
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않으며,
-- 별도 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta(JSON)에만 기록합니다.
-- JSON_MERGE_PATCH로 해당 항목만 부분 갱신되어, 이미 저장된 다른 설명은 보존됩니다. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

-- TABLE: t_logical
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_logical', '{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', '논리명 시험 설명', 'columns', JSON_OBJECT('id', '번호 설명')));
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_logical', '{"tbl_desc": "", "columns": {}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_name', '논리 ''q'' \\ 테이블', 'logical_columns', JSON_OBJECT('id', '주문번호', '-a', '하이픈', CONVERT(0x5c USING utf8mb4), '역슬래시', 'a"b', '큰따옴표', 'memo', '메모')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT CONVERT(0x346f2e20eb85bceba6acebaa8520eca080ec9ea53a20ec84a4ebaa85eab3bc20eab099ec9d8020ed9689ec979020eab3b5eca1b42c20ebb391eca081ec9db820ec9db4eba68428272d61272c20275c272c20ed81b0eb94b0ec98b4ed919c29eab3bc20eb94b0ec98b4ed919c2fec97adec8aaceb9e98ec8b9ceab08020eb93a020eab09220eab7b8eb8c80eba19c USING utf8mb4), IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모"}}') AND JSON_CONTAINS('{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_logical', '{"tbl_desc": "", "columns": {}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_name', '논리 ''q'' \\ 테이블', 'logical_columns', JSON_OBJECT('id', '주문번호', '-a', '하이픈', CONVERT(0x5c USING utf8mb4), '역슬래시', 'a"b', '큰따옴표', 'memo', '메모')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4o2. 멱등: 같은 논리명 저장을 다시 실행해도 결과 동일', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모"}}') AND JSON_CONTAINS('{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', 't_logical', '{"tbl_desc": "", "columns": {}, "logical_columns": {"memo": "메모(수정)", "new": "추가"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('memo', '메모(수정)', 'new', '추가')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4p. 논리명 갱신: 지정한 컬럼만 바뀌고(memo) 추가(new), 나머지 논리명/설명/테이블 논리명 보존', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모(수정)", "new": "추가"}}') AND JSON_CONTAINS('{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_name": "논리 ''q'' \\\\ 테이블", "logical_columns": {"id": "주문번호", "-a": "하이픈", "\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모(수정)", "new": "추가"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_name', NULL))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_name', '논리 ''q'' \\ 테이블'));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('id', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_columns', JSON_OBJECT('id', '주문번호')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('-a', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_columns', JSON_OBJECT('-a', '하이픈')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('memo', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_columns', JSON_OBJECT('memo', '메모')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4q. 논리명 조건부 삭제: 스냅샷과 같은 항목(테이블 논리명, id, ''-a'')만 지워지고, 값이 다른 항목(memo)과 나머지, 설명은 그대로', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_columns": {"\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모(수정)", "new": "추가"}}') AND JSON_CONTAINS('{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_columns": {"\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모(수정)", "new": "추가"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_name', NULL))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_name', '논리 ''q'' \\ 테이블'));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('id', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_columns', JSON_OBJECT('id', '주문번호')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('-a', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_columns', JSON_OBJECT('-a', '하이픈')));
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta
SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('memo', NULL)))
WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical'
  AND JSON_CONTAINS(description, JSON_OBJECT('logical_columns', JSON_OBJECT('memo', '메모')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4q2. 멱등: 같은 삭제를 다시 실행해도 결과 동일', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_columns": {"\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모(수정)", "new": "추가"}}') AND JSON_CONTAINS('{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_columns": {"\\\\": "역슬래시", "a\\"b": "큰따옴표", "memo": "메모(수정)", "new": "추가"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
-- zz_spec_export_smoke_7c665f zz_spec_export_smoke_7c665f.zz_smoke_meta 고아 데이터 정리 SQL (자동 생성)
-- 실제 DB에 더 이상 존재하지 않는 테이블/뷰/프로시저(또는 컬럼/파라미터)에 대해
-- zz_spec_export_smoke_7c665f.zz_smoke_meta에만 남아있는 설명을 삭제/정리합니다.
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않습니다.
-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

-- 고아 항목(실제 컬럼/파라미터에 더 이상 없음) 제거: TABLE t_logical.\
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT(CONVERT(0x5c USING utf8mb4), NULL))) WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
-- 고아 항목(실제 컬럼/파라미터에 더 이상 없음) 제거: TABLE t_logical.new
UPDATE zz_spec_export_smoke_7c665f.zz_smoke_meta SET description = JSON_MERGE_PATCH(description, JSON_OBJECT('logical_columns', JSON_OBJECT('new', NULL))) WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '4r. 논리명 고아 정리: 지정한 logical_columns 키만 제거, 나머지 논리명과 설명 보존', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_columns": {"a\\"b": "큰따옴표", "memo": "메모(수정)"}}') AND JSON_CONTAINS('{"tbl_desc": "논리명 시험 설명", "columns": {"id": "번호 설명"}, "logical_columns": {"a\\"b": "큰따옴표", "memo": "메모(수정)"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = 't_logical';
-- ===== [5] 구조 불변 =====
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '5a. 물리 FOREIGN KEY 제약 0개', IF((SELECT COUNT(*) FROM information_schema.table_constraints WHERE table_schema = 'zz_spec_export_smoke_7c665f' AND constraint_type = 'FOREIGN KEY') = 0, 'PASS', 'FAIL');
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '5b. 사용자 테이블 정의 그대로(네이티브 코멘트 유지)', IF((SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'zz_spec_export_smoke_7c665f' AND table_name = 'smoke_parent' AND column_name = 'id' AND column_comment = '네이티브 컬럼 코멘트') = 1, 'PASS', 'FAIL');
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '5c. 사용자 테이블 코멘트 그대로', IF((SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'zz_spec_export_smoke_7c665f' AND table_name = 'smoke_parent' AND table_comment = '네이티브 테이블 코멘트') = 1, 'PASS', 'FAIL');
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '5d. 임시 DB의 테이블은 3개뿐(smoke_result, smoke_parent, 관리 테이블)', IF((SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'zz_spec_export_smoke_7c665f') = 3, 'PASS', 'FAIL');

-- ===== 결과 (1~5): 전부 PASS 여야 합니다 =====
SELECT status, COUNT(*) AS cnt FROM zz_spec_export_smoke_7c665f.smoke_result GROUP BY status;
SELECT name, status FROM zz_spec_export_smoke_7c665f.smoke_result ORDER BY name;

-- ===== 환경 정보 (FAIL이 있을 때 원인 파악용. 결과를 함께 알려주세요) =====
SELECT VERSION() AS version, @@character_set_server AS cs_server, @@character_set_database AS cs_database, @@collation_database AS coll_database,
       (SELECT table_collation FROM information_schema.tables WHERE table_schema = 'zz_spec_export_smoke_7c665f' AND table_name = 'zz_smoke_meta') AS meta_table_collation;



-- ===== [6] 한글 테이블/컬럼 이름 (이 DB의 기본 문자셋이 latin1이면 여기서 실패합니다. 위의 결과/환경 정보는 이미 출력된 뒤입니다) =====
-- zz_spec_export_smoke_7c665f 설명(Description) 반영 SQL (MySQL) - 자동 생성
-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않으며,
-- 별도 관리 테이블 zz_spec_export_smoke_7c665f.zz_smoke_meta(JSON)에만 기록합니다.
-- JSON_MERGE_PATCH로 해당 항목만 부분 갱신되어, 이미 저장된 다른 설명은 보존됩니다. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');

USE `zz_spec_export_smoke_7c665f`;

CREATE TABLE IF NOT EXISTS zz_spec_export_smoke_7c665f.zz_smoke_meta (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4;

-- TABLE: 한글테이블
INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'TABLE', '한글테이블', '{"tbl_desc": "한글 설명", "columns": {"한글컬럼": "값"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('tbl_desc', '한글 설명', 'columns', JSON_OBJECT('한글컬럼', '값')));
SET NAMES utf8mb4;
SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');
USE `zz_spec_export_smoke_7c665f`;

INSERT INTO zz_spec_export_smoke_7c665f.zz_smoke_meta (db_name, object_type, object_name, description)
VALUES ('zz_spec_export_smoke_7c665f', 'FK', '한글테이블', '{"fks": {"한글컬럼": "부모.키"}}')
ON DUPLICATE KEY UPDATE
  description = JSON_MERGE_PATCH(description, JSON_OBJECT('fks', JSON_OBJECT('한글컬럼', '부모.키')));

INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '6a. 한글 이름의 설명 행 저장/조회', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"tbl_desc": "한글 설명", "columns": {"한글컬럼": "값"}}') AND JSON_CONTAINS('{"tbl_desc": "한글 설명", "columns": {"한글컬럼": "값"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'TABLE' AND object_name = '한글테이블';
INSERT INTO zz_spec_export_smoke_7c665f.smoke_result SELECT '6b. 한글 이름의 FK 행 저장/조회', IF(COUNT(*) = 1 AND SUM(JSON_CONTAINS(description, '{"fks": {"한글컬럼": "부모.키"}}') AND JSON_CONTAINS('{"fks": {"한글컬럼": "부모.키"}}', description)) = 1, 'PASS', 'FAIL') FROM zz_spec_export_smoke_7c665f.zz_smoke_meta WHERE db_name = 'zz_spec_export_smoke_7c665f' AND object_type = 'FK' AND object_name = '한글테이블';

-- ===== 최종 결과 (6 포함): 전부 PASS 여야 합니다 =====
SELECT status, COUNT(*) AS cnt FROM zz_spec_export_smoke_7c665f.smoke_result GROUP BY status;
SELECT name, status FROM zz_spec_export_smoke_7c665f.smoke_result ORDER BY name;

-- ===== 정리: 점검용 임시 DB 삭제 (결과는 위에서 이미 출력되었습니다) =====
DROP DATABASE IF EXISTS zz_spec_export_smoke_7c665f;
