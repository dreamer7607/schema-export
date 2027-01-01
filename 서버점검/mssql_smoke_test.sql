-- ============================================================================
-- SQL Server 실서버 점검 스크립트 - 자동 생성
-- 목적: 도구가 만드는 SQL(설명 MS_Description, 논리 FK 'FK_Ref')이 이 서버에서 의도대로 동작하는지 확인
-- 대상 카탈로그: DBArt   (서버/카탈로그마다 한 번씩 실행해서 결과를 알려주세요)
--
-- 사용법: 이 파일 전체를 한 번 실행하면 끝입니다 (GO 구분자를 지원하는 클라이언트: Azure Data Studio, SSMS, sqlcmd).
--   * 대상 카탈로그 안에 테스트 테이블 2개, 임시 '사용자 지정 테이블 형식' 1개, 임시 뷰 1개를 만들고, 점검한 뒤, 그 4개를 스스로 지웁니다.
--         dbo.zz_smoke_b67da9_parent
--         dbo.zz_smoke_b67da9_child
--         dbo.zz_smoke_b67da9_tt   (사용자 지정 테이블 형식 - 설명 저장 방식이 서버에서 되는지 확인하려고 만드는 임시 형식)
--         dbo.zz_smoke_b67da9_vw   (뷰 - 뷰 컬럼에 FK를 저장/읽기/삭제하는 방식이 서버에서 되는지 확인하려고 만드는 임시 뷰. 테스트 자식 테이블의 컬럼 2개만 고르는 단순 SELECT)
--     (무작위 6자리가 붙은 이름이라 기존 객체와 겹치지 않습니다. 이 4개 말고는 아무것도 만들거나 지우지 않습니다.)
--   * 점검 결과는 임시 테이블(#smoke_result, tempdb)에만 담습니다. 대상 카탈로그에는 아무것도 남지 않습니다.
--   * 맨 끝의 결과에서 PASS가 48개이고 FAIL이 없는지 확인하세요. FAIL이 있으면 그 줄의 이름을 알려주세요.
--   * 대상 카탈로그가 아닌 DB에 연결되어 있으면 테이블을 만들지 않고 첫 점검이 FAIL로 나옵니다 (아무것도 바뀌지 않습니다).
--   * 중간에 오류로 멈춰서 정리까지 못 갔다면, 아래 한 줄을 대상 카탈로그에서 실행하면 깨끗해집니다
--     (이 파일을 다시 실행해도 맨 앞에서 먼저 지웁니다):
--         IF OBJECT_ID(N'dbo.zz_smoke_b67da9_vw', N'V') IS NOT NULL DROP VIEW dbo.zz_smoke_b67da9_vw; IF OBJECT_ID(N'dbo.zz_smoke_b67da9_child', N'U') IS NOT NULL DROP TABLE dbo.zz_smoke_b67da9_child; IF OBJECT_ID(N'dbo.zz_smoke_b67da9_parent', N'U') IS NOT NULL DROP TABLE dbo.zz_smoke_b67da9_parent; IF TYPE_ID(N'dbo.zz_smoke_b67da9_tt') IS NOT NULL DROP TYPE dbo.zz_smoke_b67da9_tt;
--
-- 주의: 이 스크립트는 SQL Server에서 실행해 본 적이 없는 상태로 전달됩니다 (개발 환경에 SQL Server가 없음).
--       FAIL이나 오류가 나면 도구의 문제가 아니라 이 점검 스크립트의 문제일 수도 있으니, 결과를 그대로 알려주세요.
-- ============================================================================
SET NOCOUNT ON;
USE [DBArt];
GO

-- 이전 실행의 잔재 정리 (이 파일이 만든 이름만)
IF OBJECT_ID(N'dbo.zz_smoke_b67da9_vw', N'V') IS NOT NULL DROP VIEW dbo.zz_smoke_b67da9_vw;
IF OBJECT_ID(N'dbo.zz_smoke_b67da9_child', N'U') IS NOT NULL DROP TABLE dbo.zz_smoke_b67da9_child;
IF OBJECT_ID(N'dbo.zz_smoke_b67da9_parent', N'U') IS NOT NULL DROP TABLE dbo.zz_smoke_b67da9_parent;
IF TYPE_ID(N'dbo.zz_smoke_b67da9_tt') IS NOT NULL DROP TYPE dbo.zz_smoke_b67da9_tt;
IF OBJECT_ID(N'tempdb..#smoke_result') IS NOT NULL DROP TABLE #smoke_result;
IF OBJECT_ID(N'tempdb..#smoke_base') IS NOT NULL DROP TABLE #smoke_base;
IF OBJECT_ID(N'tempdb..#smoke_fp') IS NOT NULL DROP TABLE #smoke_fp;
IF OBJECT_ID(N'tempdb..#smoke_fk_read') IS NOT NULL DROP TABLE #smoke_fk_read;
IF OBJECT_ID(N'tempdb..#smoke_cols') IS NOT NULL DROP TABLE #smoke_cols;
IF OBJECT_ID(N'tempdb..#smoke_reset_tables') IS NOT NULL DROP TABLE #smoke_reset_tables;
IF OBJECT_ID(N'tempdb..#smoke_tt') IS NOT NULL DROP TABLE #smoke_tt;
IF OBJECT_ID(N'tempdb..#smoke_tcd') IS NOT NULL DROP TABLE #smoke_tcd;
IF OBJECT_ID(N'tempdb..#smoke_vfk_read') IS NOT NULL DROP TABLE #smoke_vfk_read;
IF OBJECT_ID(N'tempdb..#smoke_vreset') IS NOT NULL DROP TABLE #smoke_vreset;
GO

CREATE TABLE #smoke_result (name nvarchar(200) NOT NULL, status nvarchar(10) NOT NULL);
SELECT COUNT(*) AS n INTO #smoke_base FROM sys.objects WHERE is_ms_shipped = 0;
GO
INSERT INTO #smoke_result SELECT N'0. 대상 카탈로그에 연결되어 있음(DBArt)', CASE WHEN DB_NAME() COLLATE Latin1_General_CI_AS = N'DBArt' COLLATE Latin1_General_CI_AS THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [준비] 테스트 테이블 (대상 카탈로그일 때만 만든다) =====
IF DB_NAME() COLLATE Latin1_General_CI_AS = N'DBArt' COLLATE Latin1_General_CI_AS
BEGIN
    CREATE TABLE dbo.zz_smoke_b67da9_parent (
        id int NOT NULL,
        [name] nvarchar(50) NULL,
        native_c int NULL
    );
    CREATE TABLE dbo.zz_smoke_b67da9_child (
    [order_id] int NULL,
    [order_seq] int NULL,
    [item_no] int NULL,
    [it's] int NULL,
    [a]]b] int NULL,
    [x y] int NULL,
    [한글컬럼] int NULL,
    [-a] int NULL,
    [100%] int NULL,
    [a"b] int NULL
    );
    EXEC sp_addextendedproperty @name = N'MS_Description', @value = N'네이티브 설명(도구가 건드리면 안 됨)',
        @level0type = N'SCHEMA', @level0name = N'dbo', @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'native_c';
    EXEC sp_addextendedproperty @name = N'Other_Prop', @value = N'x',
        @level0type = N'SCHEMA', @level0name = N'dbo', @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'native_c';
    -- 읽기 쿼리가 '컬럼'의 FK 속성만 읽는지 확인하려고, 테이블 수준(컬럼이 아닌) 속성에 같은 이름을 일부러 넣어 둔다
    EXEC sp_addextendedproperty @name = N'FK_Ref', @value = N'테이블수준.값은_읽히면_안됨',
        @level0type = N'SCHEMA', @level0name = N'dbo', @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent';
END
GO
SELECT CHECKSUM_AGG(CHECKSUM(c.name, c.column_id, c.system_type_id, c.max_length, c.is_nullable)) AS fp INTO #smoke_fp FROM sys.columns c WHERE c.object_id IN (OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), OBJECT_ID(N'dbo.zz_smoke_b67da9_child'));
GO

-- ===== [1] 설명 반영: 신규(add) - 도구가 만든 SQL =====
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- TABLE: zz_smoke_b67da9_child
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'목적: 조회
입력: @id
경로 C:\temp\ 끝\ ''q'' "dq" 😀',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'목적: 조회
입력: @id
경로 C:\temp\ 끝\ ''q'' "dq" 😀',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
GO

-- COLUMN: zz_smoke_b67da9_child.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'주문번호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'주문번호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- COLUMN: zz_smoke_b67da9_child.order_seq
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'순번
두 줄',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_seq';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'순번
두 줄',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_seq';
END
GO

-- COLUMN: zz_smoke_b67da9_child.it's
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'설명-0',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'it''s';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'설명-0',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'it''s';
END
GO

-- COLUMN: zz_smoke_b67da9_child.a]b
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'설명-1',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'설명-1',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
GO

-- COLUMN: zz_smoke_b67da9_child.x y
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'설명-2',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'설명-2',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

-- COLUMN: zz_smoke_b67da9_child.한글컬럼
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'설명-3',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'한글컬럼';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'설명-3',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'한글컬럼';
END
GO

-- COLUMN: zz_smoke_b67da9_child.-a
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'-a', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'설명-4',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'-a';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'설명-4',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'-a';
END
GO

-- COLUMN: zz_smoke_b67da9_child.100%
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'100%', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'설명-5',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'100%';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'설명-5',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'100%';
END
GO

-- COLUMN: zz_smoke_b67da9_child.a"b
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a"b', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'설명-6',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a"b';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'설명-6',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a"b';
END
GO

-- TABLE: zz_smoke_b67da9_parent
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'부모 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'부모 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent';
END
GO

-- COLUMN: zz_smoke_b67da9_parent.id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'id', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'부모 아이디',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'부모 아이디',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'id';
END
GO

INSERT INTO #smoke_result SELECT N'1a. 설명 신규: 테이블 설명이 특수문자(줄바꿈, 따옴표, 역슬래시, 이모지)까지 그대로', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'목적: 조회
입력: @id
경로 C:\temp\ 끝\ ''q'' "dq" 😀' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'목적: 조회
입력: @id
경로 C:\temp\ 끝\ ''q'' "dq" 😀'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'1b. 설명 신규: 컬럼 설명(여러 줄 포함)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'순번
두 줄' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'순번
두 줄'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'1c. 설명 신규: 특수한 이름의 컬럼들(it''s, a]b, x y, 한글컬럼, -a, 100%, a"b)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-0' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-0'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-1' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-1'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-2' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-2'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-3' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-3'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'-a', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'-a', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-4' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-4'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'100%', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'100%', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-5' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-5'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a"b', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a"b', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-6' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-6'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [2] 논리 FK 저장: 신규(add) - 도구가 만든 SQL =====
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- FK: zz_smoke_b67da9_child.order_id (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_child.order_seq (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_seq';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_seq';
END
GO

-- FK: zz_smoke_b67da9_child.item_no (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR:TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT.CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR:TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT.CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
GO

-- FK: zz_smoke_b67da9_child.it's (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'it''s';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'it''s';
END
GO

-- FK: zz_smoke_b67da9_child.a]b (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
GO

-- FK: zz_smoke_b67da9_child.x y (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

-- FK: zz_smoke_b67da9_child.한글컬럼 (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'한글컬럼';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'한글컬럼';
END
GO

-- FK: zz_smoke_b67da9_child.-a (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'-a', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'-a';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'-a';
END
GO

-- FK: zz_smoke_b67da9_child.100% (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'100%', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'100%';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'100%';
END
GO

-- FK: zz_smoke_b67da9_child.a"b (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a"b', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a"b';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a"b';
END
GO

INSERT INTO #smoke_result SELECT N'2a. FK_Ref 신규: 복합 관계명, 최대 길이(386자) 값', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI:zz_smoke_b67da9_parent.name'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR:TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT.CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR:TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT.CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'2b. FK_Ref 신규: 특수한 이름의 컬럼들', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'-a', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'-a', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'100%', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'100%', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a"b', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a"b', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'2c. 같은 컬럼의 MS_Description과 FK_Ref가 공존(FK를 넣어도 설명은 그대로)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI:zz_smoke_b67da9_parent.id'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3] 갱신(update): 설명과 FK를 함께 갱신, 일부 컬럼은 생략 =====
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- TABLE: zz_smoke_b67da9_child
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'갱신된 설명
두 번째 줄 ''q''',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'갱신된 설명
두 번째 줄 ''q''',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
GO

-- COLUMN: zz_smoke_b67da9_child.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'주문번호(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'주문번호(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_child.order_id (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI2:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI2:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_child.x y (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R3:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R3:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

INSERT INTO #smoke_result SELECT N'3a. 갱신: 바뀐 설명/FK 값 반영 + 새로 추가한 FK', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'갱신된 설명
두 번째 줄 ''q''' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'갱신된 설명
두 번째 줄 ''q'''))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호(수정)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호(수정)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI2:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI2:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R3:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R3:zz_smoke_b67da9_parent.name'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3b. 갱신하지 않은 컬럼은 그대로(생략한 컬럼의 FK/설명 보존)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI:zz_smoke_b67da9_parent.name'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'순번
두 줄' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'순번
두 줄'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ----- 같은 스크립트 재실행(멱등) -----
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- TABLE: zz_smoke_b67da9_child
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'갱신된 설명
두 번째 줄 ''q''',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'갱신된 설명
두 번째 줄 ''q''',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
GO

-- COLUMN: zz_smoke_b67da9_child.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'주문번호(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'주문번호(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_child.order_id (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI2:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'FK_OI2:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_child.x y (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R3:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R3:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

INSERT INTO #smoke_result SELECT N'3c. 멱등: 같은 갱신을 다시 실행해도 결과 동일, 속성은 컬럼마다 정확히 1개', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'갱신된 설명
두 번째 줄 ''q''' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'갱신된 설명
두 번째 줄 ''q'''))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호(수정)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호(수정)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI2:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI2:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R3:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R3:zz_smoke_b67da9_parent.name'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3d] 추출 쿼리: 도구가 1번 메뉴에서 FK를 읽을 때 보내는 쿼리를 그대로 실행 =====
CREATE TABLE #smoke_fk_read (object_id int NOT NULL, column_name nvarchar(128) NOT NULL, fk_value nvarchar(4000) NULL);
GO
INSERT INTO #smoke_fk_read SELECT ep.major_id AS object_id, c.name AS column_name, CAST(ep.value AS nvarchar(4000)) AS fk_value FROM sys.extended_properties ep JOIN sys.columns c ON c.object_id = ep.major_id AND c.column_id = ep.minor_id WHERE ep.class = 1 AND ep.minor_id > 0 AND ep.name = N'FK_Ref' ORDER BY ep.major_id, c.column_id;
GO

INSERT INTO #smoke_result SELECT N'3d. 추출 쿼리: 저장된 FK 10건(복합 관계명, 386자, 특수한 이름 포함)을 컬럼/값 그대로 읽음', CASE WHEN EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'order_id' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'FK_OI2:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'FK_OI2:zz_smoke_b67da9_parent.id')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'order_seq' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'FK_OI:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'FK_OI:zz_smoke_b67da9_parent.name')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'item_no' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR:TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT.CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR:TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT.CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'it''s' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'a]b' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'x y' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'R3:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'R3:zz_smoke_b67da9_parent.name')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'한글컬럼' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'-a' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'100%' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id')) AND EXISTS (SELECT 1 FROM #smoke_fk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.column_name COLLATE Latin1_General_BIN2 = N'a"b' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.fk_value) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id')) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3e. 추출 쿼리: 컬럼의 FK 속성만 읽음 - 정확히 10건, 부모 테이블의 테이블 수준 FK 속성/설명/다른 속성은 읽지 않음', CASE WHEN (SELECT COUNT(*) FROM #smoke_fk_read) = 10 AND (SELECT COUNT(*) FROM #smoke_fk_read WHERE object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')) = 10 AND (SELECT COUNT(*) FROM #smoke_fk_read WHERE object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')) = 0 THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3f] 칸을 비운 FK의 조건부 삭제 - 도구가 만든 SQL =====
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- FK 삭제: zz_smoke_b67da9_child.order_seq (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId')
      AND ep.name = N'FK_Ref'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'FK_OI:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_seq';
END
GO

-- FK 삭제: zz_smoke_b67da9_child.x y (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'FK_Ref'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'옛값.스냅샷과_다름' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

INSERT INTO #smoke_result SELECT N'3f. 조건부 삭제: 현재 값이 스냅샷과 같은 FK(order_seq)는 지워짐', CASE WHEN NOT EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'FK_Ref') THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3g. 조건부 삭제: 현재 값이 스냅샷과 다른 FK(x y, 다른 사람이 바꾼 값)는 지워지지 않고 그대로', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R3:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R3:zz_smoke_b67da9_parent.name'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3h. 조건부 삭제: 삭제 대상이 아닌 컬럼의 FK/설명/네이티브 속성은 그대로', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI2:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI2:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'순번
두 줄' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'순번
두 줄'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'네이티브 설명(도구가 건드리면 안 됨)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'네이티브 설명(도구가 건드리면 안 됨)'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ----- 같은 삭제 SQL 재실행(멱등) -----
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- FK 삭제: zz_smoke_b67da9_child.order_seq (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_seq', 'ColumnId')
      AND ep.name = N'FK_Ref'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'FK_OI:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_seq';
END
GO

-- FK 삭제: zz_smoke_b67da9_child.x y (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'FK_Ref'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'옛값.스냅샷과_다름' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

INSERT INTO #smoke_result SELECT N'3i. 멱등: 같은 삭제를 다시 실행해도 결과 동일(오류 없이, 남은 FK 그대로)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R3:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R3:zz_smoke_b67da9_parent.name'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI2:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI2:zz_smoke_b67da9_parent.id'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3j] 참조 확인 쿼리: 도구가 추출 때 저장된 FK의 부모를 확인하려고 보내는 쿼리를 그대로 실행 =====
CREATE TABLE #smoke_cols (table_name nvarchar(128) NOT NULL, column_name nvarchar(128) NOT NULL);
GO
INSERT INTO #smoke_cols SELECT t.name AS table_name, c.name AS column_name FROM sys.objects t JOIN sys.columns c ON c.object_id = t.object_id WHERE t.type IN ('U', 'V');
GO

INSERT INTO #smoke_result SELECT N'3j. 참조 확인 쿼리: 부모 테이블의 컬럼(id, name, native_c)을 정확히 읽고, 자식 테이블의 특수한 이름 컬럼도 읽음', CASE WHEN EXISTS (SELECT 1 FROM #smoke_cols c WHERE c.table_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent' COLLATE Latin1_General_BIN2 AND c.column_name COLLATE Latin1_General_BIN2 = N'id' COLLATE Latin1_General_BIN2) AND EXISTS (SELECT 1 FROM #smoke_cols c WHERE c.table_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent' COLLATE Latin1_General_BIN2 AND c.column_name COLLATE Latin1_General_BIN2 = N'name' COLLATE Latin1_General_BIN2) AND EXISTS (SELECT 1 FROM #smoke_cols c WHERE c.table_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent' COLLATE Latin1_General_BIN2 AND c.column_name COLLATE Latin1_General_BIN2 = N'native_c' COLLATE Latin1_General_BIN2) AND EXISTS (SELECT 1 FROM #smoke_cols c WHERE c.table_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_child' COLLATE Latin1_General_BIN2 AND c.column_name COLLATE Latin1_General_BIN2 = N'a]b' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3k] 메뉴 3 FK 초기화: 부모 테이블에 FK를 저장해 두고, 초기화 SQL이 그 FK만 지우는지 확인 =====
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- FK: zz_smoke_b67da9_parent.id (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'id';
END
GO

-- FK: zz_smoke_b67da9_parent.name (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'name', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'R:zz.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'name';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'R:zz.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'name';
END
GO

INSERT INTO #smoke_result SELECT N'3k. 초기화 준비: 부모 테이블에 FK 2건이 저장됨', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'name', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'name', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R:zz.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R:zz.name'))) THEN N'PASS' ELSE N'FAIL' END;
GO

CREATE TABLE #smoke_reset_tables (object_id int NOT NULL, schema_name nvarchar(128) NOT NULL, table_name nvarchar(128) NOT NULL);
GO
INSERT INTO #smoke_reset_tables SELECT o.object_id, s.name AS schema_name, o.name AS table_name FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id WHERE o.type IN ('U', 'V');
GO

INSERT INTO #smoke_result SELECT N'3l. 초기화 조회 쿼리(도구가 메뉴 3에서 보내는 쿼리): 부모/자식 테이블의 스키마와 이름을 읽음', CASE WHEN EXISTS (SELECT 1 FROM #smoke_reset_tables r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND r.schema_name = N'dbo' AND r.table_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent' COLLATE Latin1_General_BIN2) AND EXISTS (SELECT 1 FROM #smoke_reset_tables r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.table_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_child' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

-- 도구가 만든 FK 초기화 SQL (부모 테이블의 FK만 대상)
-- DBArt 테이블/뷰 FK 초기화 SQL (자동 생성)
-- 조회된 테이블의 컬럼에서 FK 확장 속성(FK_Ref)만 지웁니다. 테이블/컬럼 정의, 설명(MS_Description), 다른 속성은 건드리지 않습니다.
-- 이 파일을 만든 뒤 FK가 바뀌었더라도 그 시점의 값과 상관없이 지웁니다. 지우기 전 값은 아래 주석에 남겨 두었습니다.
-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요.

USE [DBArt];
GO

-- FK 초기화: dbo.zz_smoke_b67da9_parent.id (삭제 전 값: R:zz.id)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'id';
END
GO

-- FK 초기화: dbo.zz_smoke_b67da9_parent.name (삭제 전 값: R:zz.name)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'name', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_parent',
        @level2type = N'COLUMN', @level2name = N'name';
END
GO

INSERT INTO #smoke_result SELECT N'3m. 초기화: 지정한 테이블(부모)의 FK는 지워지고, 다른 테이블(자식)의 FK와 모든 설명은 그대로', CASE WHEN NOT EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.name = N'FK_Ref' AND ep.minor_id > 0) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'R3:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'R3:zz_smoke_b67da9_parent.name'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'네이티브 설명(도구가 건드리면 안 됨)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'네이티브 설명(도구가 건드리면 안 됨)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'갱신된 설명
두 번째 줄 ''q''' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'갱신된 설명
두 번째 줄 ''q'''))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3n] 사용자 지정 테이블 형식: 형식 자체는 TYPE, 형식 컬럼은 TYPE + COLUMN으로 설명을 저장/읽기 (SQL Server 2022에서 TABLE_TYPE은 오류 15600이라 쓰지 않음) =====
-- 점검용 임시 사용자 지정 테이블 형식을 만든다 (이 파일에서만 만들고 끝에서 지웁니다. 도구는 형식을 만들지 못합니다)
IF DB_NAME() COLLATE Latin1_General_CI_AS = N'DBArt' COLLATE Latin1_General_CI_AS
BEGIN
    EXEC(N'CREATE TYPE dbo.zz_smoke_b67da9_tt AS TABLE (a int NULL, b int NULL)');
END
GO

-- ----- 도구가 만든 SQL: 형식 자체(TYPE)와 형식 컬럼(TYPE + COLUMN)의 설명 -----
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- TABLE TYPE: zz_smoke_b67da9_tt
IF NOT EXISTS (
    SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', N'zz_smoke_b67da9_tt', NULL, NULL)
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'형식 설명 ''q'' \ 😀',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = N'zz_smoke_b67da9_tt';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'형식 설명 ''q'' \ 😀',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = N'zz_smoke_b67da9_tt';
END
GO

-- TABLE TYPE COLUMN: zz_smoke_b67da9_tt.a
IF NOT EXISTS (
    SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', N'zz_smoke_b67da9_tt', N'COLUMN', N'a')
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'형식 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = N'zz_smoke_b67da9_tt',
        @level2type = N'COLUMN', @level2name = N'a';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'형식 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = N'zz_smoke_b67da9_tt',
        @level2type = N'COLUMN', @level2name = N'a';
END
GO

INSERT INTO #smoke_result SELECT N'3n. 형식 설명 반영: 형식 자체(TYPE)의 MS_Description이 저장되고 fn_listextendedproperty로 읽힘', CASE WHEN EXISTS (SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', N'zz_smoke_b67da9_tt', NULL, NULL) p WHERE CONVERT(nvarchar(4000), p.value) COLLATE Latin1_General_BIN2 = N'형식 설명 ''q'' \ 😀' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3o. 형식 컬럼 설명 반영: TYPE + COLUMN 조합으로 컬럼 설명이 저장되고 읽힘', CASE WHEN EXISTS (SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', N'zz_smoke_b67da9_tt', N'COLUMN', N'a') p WHERE CONVERT(nvarchar(4000), p.value) COLLATE Latin1_General_BIN2 = N'형식 컬럼 설명' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

CREATE TABLE #smoke_tt (user_type_id int NOT NULL, type_table_object_id int NOT NULL, schema_name nvarchar(128) NOT NULL, type_name nvarchar(128) NOT NULL, type_desc nvarchar(4000) NULL);
GO
INSERT INTO #smoke_tt SELECT tt.user_type_id, tt.type_table_object_id, s.name AS schema_name, tt.name AS type_name, CAST(ep.value AS nvarchar(4000)) AS type_desc FROM sys.table_types tt JOIN sys.schemas s ON s.schema_id = tt.schema_id LEFT JOIN sys.extended_properties ep ON ep.class = 6 AND ep.major_id = tt.user_type_id AND ep.minor_id = 0 AND ep.name = 'MS_Description' WHERE tt.is_user_defined = 1 AND 1 = 1 AND 1 = 1 ORDER BY tt.name;
GO

INSERT INTO #smoke_result SELECT N'3p. 추출 쿼리(도구가 1번 메뉴에서 형식을 읽을 때 보내는 쿼리): 임시 형식과 그 설명을 읽음', CASE WHEN EXISTS (SELECT 1 FROM #smoke_tt t WHERE t.type_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_tt' COLLATE Latin1_General_BIN2 AND t.schema_name = N'dbo' AND t.type_desc COLLATE Latin1_General_BIN2 = N'형식 설명 ''q'' \ 😀' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3q. 형식 컬럼 읽기: 형식의 컬럼(a, b)을 sys.columns로 읽을 수 있음(type_table_object_id)', CASE WHEN (SELECT COUNT(*) FROM #smoke_tt t JOIN sys.columns c ON c.object_id = t.type_table_object_id WHERE t.type_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_tt' COLLATE Latin1_General_BIN2) = 2 THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3r] 추출 쿼리: 도구가 1번 메뉴에서 형식 컬럼 설명을 읽을 때 보내는 쿼리를 그대로 실행 =====
CREATE TABLE #smoke_tcd (column_name nvarchar(128) NOT NULL, column_desc nvarchar(4000) NULL);
GO
INSERT INTO #smoke_tcd SELECT c.name AS column_name, CAST(p.value AS nvarchar(4000)) AS column_desc FROM sys.columns c OUTER APPLY sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', N'zz_smoke_b67da9_tt', N'COLUMN', c.name) p WHERE c.object_id = (SELECT type_table_object_id FROM sys.table_types WHERE name = N'zz_smoke_b67da9_tt' AND schema_id = SCHEMA_ID(N'dbo'));
GO

INSERT INTO #smoke_result SELECT N'3r. 형식 컬럼 설명 읽기 쿼리: 설명이 있는 컬럼(a)은 값이 나오고, 설명이 없는 컬럼(b)은 NULL이며, 컬럼은 정확히 2개', CASE WHEN EXISTS (SELECT 1 FROM #smoke_tcd r WHERE r.column_name = N'a' AND r.column_desc COLLATE Latin1_General_BIN2 = N'형식 컬럼 설명' COLLATE Latin1_General_BIN2) AND EXISTS (SELECT 1 FROM #smoke_tcd r WHERE r.column_name = N'b' AND r.column_desc IS NULL) AND (SELECT COUNT(*) FROM #smoke_tcd) = 2 THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3t] 메뉴 1 설명 수정 스크립트(형식/형식 컬럼): 도구가 만든 스크립트에 설명을 채워 실행 =====
-- DBArt 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 'SET @DescriptionValue = N'';' 에서 N'' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 테이블/컬럼/인덱스/뷰 같은 구조는 바꾸지 않고, MS_Description 확장 속성만 추가/수정합니다. (스키마는 'dbo'로 가정)
-- 이름이 틀리면(없는 객체) 서버가 오류를 내고 아무것도 바뀌지 않습니다. 실행 전 반드시 직접 검토하세요.

USE [DBArt];
GO

-- [1/1] 사용자 지정 테이블 형식: dbo.zz_smoke_b67da9_tt
-- ★ 아래 SET 줄의 N'' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개로 입력. 줄바꿈은 N'첫 줄' + NCHAR(13) + NCHAR(10) + N'둘째 줄' 처럼 잇기. 비워 두면 빈 설명이 저장됩니다)
DECLARE @DescriptionValue NVARCHAR(4000);
SET @DescriptionValue = N'형식 새 설명';

DECLARE @TypeName SYSNAME = N'zz_smoke_b67da9_tt';

IF EXISTS (
    SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', @TypeName, NULL, NULL)
)
BEGIN
    EXEC sys.sp_updateextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = @TypeName;
END
ELSE
BEGIN
    EXEC sys.sp_addextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = @TypeName;
END
GO

-- DBArt 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 'SET @DescriptionValue = N'';' 에서 N'' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 테이블/컬럼/인덱스/뷰 같은 구조는 바꾸지 않고, MS_Description 확장 속성만 추가/수정합니다. (스키마는 'dbo'로 가정)
-- 이름이 틀리면(없는 객체) 서버가 오류를 내고 아무것도 바뀌지 않습니다. 실행 전 반드시 직접 검토하세요.

USE [DBArt];
GO

-- [1/1] 사용자 지정 테이블 형식 컬럼: dbo.zz_smoke_b67da9_tt.a
-- ★ 아래 SET 줄의 N'' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개로 입력. 줄바꿈은 N'첫 줄' + NCHAR(13) + NCHAR(10) + N'둘째 줄' 처럼 잇기. 비워 두면 빈 설명이 저장됩니다)
DECLARE @DescriptionValue NVARCHAR(4000);
SET @DescriptionValue = N'형식 컬럼 새 설명';

DECLARE @TypeName SYSNAME = N'zz_smoke_b67da9_tt';
DECLARE @ColumnName SYSNAME = N'a';

IF EXISTS (
    SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', @TypeName, N'COLUMN', @ColumnName)
)
BEGIN
    EXEC sys.sp_updateextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = @TypeName,
        @level2type = N'COLUMN', @level2name = @ColumnName;
END
ELSE
BEGIN
    EXEC sys.sp_addextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TYPE', @level1name = @TypeName,
        @level2type = N'COLUMN', @level2name = @ColumnName;
END
GO

INSERT INTO #smoke_result SELECT N'3t. 설명 수정 스크립트(형식): 입력 줄에 채운 설명이 형식 설명으로 갱신됨(있던 설명을 update)', CASE WHEN EXISTS (SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', N'zz_smoke_b67da9_tt', NULL, NULL) p WHERE CONVERT(nvarchar(4000), p.value) COLLATE Latin1_General_BIN2 = N'형식 새 설명' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3u. 설명 수정 스크립트(형식 컬럼): 입력 줄에 채운 설명이 형식 컬럼 설명으로 갱신됨', CASE WHEN EXISTS (SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'dbo', N'TYPE', N'zz_smoke_b67da9_tt', N'COLUMN', N'a') p WHERE CONVERT(nvarchar(4000), p.value) COLLATE Latin1_General_BIN2 = N'형식 컬럼 새 설명' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

-- 임시 형식 삭제
IF TYPE_ID(N'dbo.zz_smoke_b67da9_tt') IS NOT NULL DROP TYPE dbo.zz_smoke_b67da9_tt;
GO

-- ===== [3s] 메뉴 1 설명 수정 스크립트(테이블/컬럼): 도구가 만든 스크립트에 설명을 채워 실행 =====
-- (a) 설명이 이미 있는 테이블(CHILD) -> update 분기, (b) 설명이 없는 테이블(PARENT) -> add 분기, (c) 컬럼 2개: order_id(이미 있음 -> update), item_no(이미 있음 -> update)
-- DBArt 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 'SET @DescriptionValue = N'';' 에서 N'' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 테이블/컬럼/인덱스/뷰 같은 구조는 바꾸지 않고, MS_Description 확장 속성만 추가/수정합니다. (스키마는 'dbo'로 가정)
-- 이름이 틀리면(없는 객체) 서버가 오류를 내고 아무것도 바뀌지 않습니다. 실행 전 반드시 직접 검토하세요.

USE [DBArt];
GO

-- [1/1] 테이블: dbo.zz_smoke_b67da9_child
-- ★ 아래 SET 줄의 N'' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개로 입력. 줄바꿈은 N'첫 줄' + NCHAR(13) + NCHAR(10) + N'둘째 줄' 처럼 잇기. 비워 두면 빈 설명이 저장됩니다)
DECLARE @DescriptionValue NVARCHAR(4000);
SET @DescriptionValue = N'수정된 테이블 설명(갱신)';

DECLARE @TableName SYSNAME = N'zz_smoke_b67da9_child';

IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.class = 1
      AND ep.major_id = OBJECT_ID(N'dbo.' + @TableName)
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sys.sp_updateextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName;
END
ELSE
BEGIN
    EXEC sys.sp_addextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName;
END
GO

-- DBArt 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 'SET @DescriptionValue = N'';' 에서 N'' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 테이블/컬럼/인덱스/뷰 같은 구조는 바꾸지 않고, MS_Description 확장 속성만 추가/수정합니다. (스키마는 'dbo'로 가정)
-- 이름이 틀리면(없는 객체) 서버가 오류를 내고 아무것도 바뀌지 않습니다. 실행 전 반드시 직접 검토하세요.

USE [DBArt];
GO

-- [1/1] 테이블: dbo.zz_smoke_b67da9_parent
-- ★ 아래 SET 줄의 N'' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개로 입력. 줄바꿈은 N'첫 줄' + NCHAR(13) + NCHAR(10) + N'둘째 줄' 처럼 잇기. 비워 두면 빈 설명이 저장됩니다)
DECLARE @DescriptionValue NVARCHAR(4000);
SET @DescriptionValue = N'새 테이블 설명 ''q'' 한글';

DECLARE @TableName SYSNAME = N'zz_smoke_b67da9_parent';

IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.class = 1
      AND ep.major_id = OBJECT_ID(N'dbo.' + @TableName)
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sys.sp_updateextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName;
END
ELSE
BEGIN
    EXEC sys.sp_addextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName;
END
GO

-- DBArt 설명 수정 스크립트 (자동 생성)
-- 사용법: 각 블록의 'SET @DescriptionValue = N'';' 에서 N'' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.
-- 테이블/컬럼/인덱스/뷰 같은 구조는 바꾸지 않고, MS_Description 확장 속성만 추가/수정합니다. (스키마는 'dbo'로 가정)
-- 이름이 틀리면(없는 객체) 서버가 오류를 내고 아무것도 바뀌지 않습니다. 실행 전 반드시 직접 검토하세요.

USE [DBArt];
GO

-- [1/2] 테이블 컬럼: dbo.zz_smoke_b67da9_child.order_id
-- ★ 아래 SET 줄의 N'' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개로 입력. 줄바꿈은 N'첫 줄' + NCHAR(13) + NCHAR(10) + N'둘째 줄' 처럼 잇기. 비워 두면 빈 설명이 저장됩니다)
DECLARE @DescriptionValue NVARCHAR(4000);
SET @DescriptionValue = N'수정된 컬럼 설명(갱신)';

DECLARE @TableName SYSNAME = N'zz_smoke_b67da9_child';
DECLARE @ColumnName SYSNAME = N'order_id';

IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.class = 1
      AND ep.major_id = OBJECT_ID(N'dbo.' + @TableName)
      AND ep.minor_id = (
            SELECT c.column_id FROM sys.columns c
            WHERE c.object_id = OBJECT_ID(N'dbo.' + @TableName) AND c.name = @ColumnName
        )
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sys.sp_updateextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName,
        @level2type = N'COLUMN', @level2name = @ColumnName;
END
ELSE
BEGIN
    EXEC sys.sp_addextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName,
        @level2type = N'COLUMN', @level2name = @ColumnName;
END
GO

-- [2/2] 테이블 컬럼: dbo.zz_smoke_b67da9_child.item_no
-- ★ 아래 SET 줄의 N'' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개로 입력. 줄바꿈은 N'첫 줄' + NCHAR(13) + NCHAR(10) + N'둘째 줄' 처럼 잇기. 비워 두면 빈 설명이 저장됩니다)
DECLARE @DescriptionValue NVARCHAR(4000);
SET @DescriptionValue = N'새 컬럼 설명 \ 역슬래시 포함';

DECLARE @TableName SYSNAME = N'zz_smoke_b67da9_child';
DECLARE @ColumnName SYSNAME = N'item_no';

IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.class = 1
      AND ep.major_id = OBJECT_ID(N'dbo.' + @TableName)
      AND ep.minor_id = (
            SELECT c.column_id FROM sys.columns c
            WHERE c.object_id = OBJECT_ID(N'dbo.' + @TableName) AND c.name = @ColumnName
        )
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sys.sp_updateextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName,
        @level2type = N'COLUMN', @level2name = @ColumnName;
END
ELSE
BEGIN
    EXEC sys.sp_addextendedproperty
        @name = N'MS_Description', @value = @DescriptionValue,
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE',  @level1name = @TableName,
        @level2type = N'COLUMN', @level2name = @ColumnName;
END
GO

INSERT INTO #smoke_result SELECT N'3s. 설명 수정 스크립트(테이블): 있던 설명은 갱신(update)되고, 없던 테이블은 추가(add)됨', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'수정된 테이블 설명(갱신)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'수정된 테이블 설명(갱신)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'새 테이블 설명 ''q'' 한글' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'새 테이블 설명 ''q'' 한글'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3v. 설명 수정 스크립트(컬럼): 컬럼 2개에 채운 설명이 각각 정확히 저장됨(역슬래시 포함), 설명은 컬럼마다 정확히 1개', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'수정된 컬럼 설명(갱신)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'수정된 컬럼 설명(갱신)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'새 컬럼 설명 \ 역슬래시 포함' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'새 컬럼 설명 \ 역슬래시 포함'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3w. 설명 수정 스크립트: 같은 컬럼의 FK 속성과 다른 컬럼의 설명은 그대로(설명만 수정)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI2:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI2:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'설명-1' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'설명-1'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'네이티브 설명(도구가 건드리면 안 됨)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'네이티브 설명(도구가 건드리면 안 됨)'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3x] 뷰 컬럼의 FK: 점검용 임시 뷰를 만든다 (이 파일에서만 만들고 끝에서 지웁니다. 도구는 뷰를 만들지 못합니다) =====
IF DB_NAME() COLLATE Latin1_General_CI_AS = N'DBArt' COLLATE Latin1_General_CI_AS
BEGIN
    EXEC(N'CREATE VIEW dbo.zz_smoke_b67da9_vw AS SELECT [order_id], [item_no] FROM dbo.zz_smoke_b67da9_child');
END
GO

INSERT INTO #smoke_result SELECT N'3x. 임시 뷰가 만들어짐(점검 준비)', CASE WHEN OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') IS NOT NULL AND OBJECTPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), 'IsView') = 1 THEN N'PASS' ELSE N'FAIL' END;
GO

-- 도구가 만든 SQL: 뷰 설명 + 뷰 컬럼 설명 + 뷰 컬럼 FK 2건(하나, 여러 참조)
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- VIEW: zz_smoke_b67da9_vw
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
GO

-- VIEW COLUMN: zz_smoke_b67da9_vw.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'뷰 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'뷰 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_vw.order_id (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'FK_V:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'FK_V:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_vw.item_no (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
GO

INSERT INTO #smoke_result SELECT N'3y. 뷰 컬럼 FK 저장(VIEW + COLUMN 수준): 값이 정확히 저장되고(여러 참조 값 포함) 컬럼마다 정확히 1개, 뷰 설명/컬럼 설명은 별개로 저장됨', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_V:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_V:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'뷰 설명 ''q'' \ 한글' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'뷰 설명 ''q'' \ 한글'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'뷰 컬럼 설명' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'뷰 컬럼 설명'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- 같은 SQL을 다시 실행(멱등) 후, 값이 바뀐 SQL(갱신)
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- VIEW: zz_smoke_b67da9_vw
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
GO

-- VIEW COLUMN: zz_smoke_b67da9_vw.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'뷰 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'뷰 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_vw.order_id (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'FK_V:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'FK_V:zz_smoke_b67da9_parent.id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_vw.item_no (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
GO

INSERT INTO #smoke_result SELECT N'3z. 뷰 컬럼 FK 멱등: 같은 SQL을 다시 실행해도 결과가 같고 속성은 컬럼마다 정확히 1개', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_V:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_V:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- VIEW: zz_smoke_b67da9_vw
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
GO

-- VIEW COLUMN: zz_smoke_b67da9_vw.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId')
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'뷰 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'뷰 컬럼 설명',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_vw.order_id (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'FK_V2:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'FK_V2:zz_smoke_b67da9_parent.name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK: zz_smoke_b67da9_vw.item_no (논리 FK 정보 저장, 물리 FK 아님)
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId')
      AND ep.name = N'FK_Ref'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'FK_Ref', @value = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'FK_Ref', @value = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
GO

INSERT INTO #smoke_result SELECT N'3aa. 뷰 컬럼 FK 갱신: 바뀐 값만 갱신되고 같은 값(item_no)과 뷰 설명은 그대로, 속성은 컬럼마다 정확히 1개', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_V2:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_V2:zz_smoke_b67da9_parent.name'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'뷰 설명 ''q'' \ 한글' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'뷰 설명 ''q'' \ 한글'))) THEN N'PASS' ELSE N'FAIL' END;
GO

CREATE TABLE #smoke_vfk_read (object_id int NOT NULL, column_name nvarchar(128) NOT NULL, fk_value nvarchar(4000) NULL);
GO
INSERT INTO #smoke_vfk_read SELECT ep.major_id AS object_id, c.name AS column_name, CAST(ep.value AS nvarchar(4000)) AS fk_value FROM sys.extended_properties ep JOIN sys.columns c ON c.object_id = ep.major_id AND c.column_id = ep.minor_id WHERE ep.class = 1 AND ep.minor_id > 0 AND ep.name = N'FK_Ref' ORDER BY ep.major_id, c.column_id;
GO

INSERT INTO #smoke_result SELECT N'3ab. 추출 쿼리(도구가 2번 메뉴에서 FK를 읽을 때 보내는 쿼리): 뷰 컬럼의 FK도 읽음(객체 id, 컬럼, 값이 정확히 일치)', CASE WHEN EXISTS (SELECT 1 FROM #smoke_vfk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND r.column_name COLLATE Latin1_General_BIN2 = N'order_id' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'FK_V2:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2) AND EXISTS (SELECT 1 FROM #smoke_vfk_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND r.column_name COLLATE Latin1_General_BIN2 = N'item_no' COLLATE Latin1_General_BIN2 AND r.fk_value COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

CREATE TABLE #smoke_vreset (object_id int NOT NULL, schema_name nvarchar(128) NOT NULL, table_name nvarchar(128) NOT NULL);
GO
INSERT INTO #smoke_vreset SELECT o.object_id, s.name AS schema_name, o.name AS table_name FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id WHERE o.type IN ('U', 'V');
GO

INSERT INTO #smoke_result SELECT N'3ac. 초기화 대상 조회 쿼리(도구가 4번 메뉴에서 보내는 쿼리): 뷰도 (스키마, 이름)으로 읽음', CASE WHEN EXISTS (SELECT 1 FROM #smoke_vreset r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND r.schema_name = N'dbo' AND r.table_name COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_vw' COLLATE Latin1_General_BIN2) THEN N'PASS' ELSE N'FAIL' END;
GO

-- 도구가 만든 뷰 FK 삭제 SQL (칸을 비움: order_id는 스냅샷이 현재 값과 같아 삭제, item_no는 스냅샷이 옛 값이라 보존)
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / FK_Ref(논리 FK) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- VIEW: zz_smoke_b67da9_vw
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = 0
      AND ep.name = N'MS_Description'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'MS_Description', @value = N'뷰 설명 ''q'' \ 한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw';
END
GO

-- FK 삭제: zz_smoke_b67da9_vw.order_id (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId')
      AND ep.name = N'FK_Ref'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'FK_V2:zz_smoke_b67da9_parent.name' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- FK 삭제: zz_smoke_b67da9_vw.item_no (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId')
      AND ep.name = N'FK_Ref'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'옛값.스냅샷과_다름' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'FK_Ref',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'VIEW', @level1name = N'zz_smoke_b67da9_vw',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
GO

INSERT INTO #smoke_result SELECT N'3ad. 뷰 컬럼 FK 조건부 삭제: 현재 값이 스냅샷과 같은 컬럼만 지워지고, 다르면 보존되며 뷰 설명은 그대로', CASE WHEN NOT EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_vw'), N'item_no', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'zz_smoke_b67da9_parent.id, zz_smoke_b67da9_child.order_id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_vw') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'뷰 설명 ''q'' \ 한글' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'뷰 설명 ''q'' \ 한글'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'3ae. 뷰 FK 작업이 테이블의 FK와 설명을 건드리지 않음(자식 테이블 컬럼의 FK/설명은 그대로)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'FK_Ref' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'FK_OI2:zz_smoke_b67da9_parent.id' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'FK_OI2:zz_smoke_b67da9_parent.id'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'수정된 테이블 설명(갱신)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'수정된 테이블 설명(갱신)'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3L] 논리명(Logical_Name): 도구가 만든 SQL로 테이블/컬럼 논리명 저장(설명 MS_Description과 별개의 속성) =====
-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / Logical_Name(논리명) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- 논리명(테이블): zz_smoke_b67da9_child
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = 0
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'논리 ''테이블'' \ 😀',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'논리 ''테이블'' \ 😀',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
GO

-- 논리명(컬럼): zz_smoke_b67da9_child.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'주문번호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'주문번호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- 논리명(컬럼): zz_smoke_b67da9_child.a]b
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId')
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'대괄호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'대괄호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
GO

-- 논리명(컬럼): zz_smoke_b67da9_child.it's
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId')
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'따옴표',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'it''s';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'따옴표',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'it''s';
END
GO

-- 논리명(컬럼): zz_smoke_b67da9_child.x y
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'공백',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'공백',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

-- 논리명(컬럼): zz_smoke_b67da9_child.한글컬럼
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId')
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'한글컬럼';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'한글',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'한글컬럼';
END
GO

INSERT INTO #smoke_result SELECT N'3L-a. 논리명 신규 저장: 테이블(작은따옴표/역슬래시/이모지)과 컬럼('']'', "''", 공백, 한글 이름) 값이 그대로 저장', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'논리 ''테이블'' \ 😀' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'논리 ''테이블'' \ 😀'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'대괄호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'대괄호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'it''s', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'따옴표' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'따옴표'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'공백' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'공백'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'한글컬럼', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'한글' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'한글'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / Logical_Name(논리명) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- 논리명(테이블): zz_smoke_b67da9_child
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = 0
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'테이블 논리명(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'테이블 논리명(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
GO

-- 논리명(컬럼): zz_smoke_b67da9_child.order_id
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId')
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'주문번호(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'주문번호(수정)',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'order_id';
END
GO

-- 논리명(컬럼): zz_smoke_b67da9_child.item_no
IF NOT EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId')
      AND ep.name = N'Logical_Name'
)
BEGIN
    EXEC sp_addextendedproperty
        @name = N'Logical_Name', @value = N'품목번호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
ELSE
BEGIN
    EXEC sp_updateextendedproperty
        @name = N'Logical_Name', @value = N'품목번호',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'item_no';
END
GO

INSERT INTO #smoke_result SELECT N'3L-b. 논리명 갱신/추가: 지정한 컬럼만 바뀌고(order_id) 추가(item_no), 나머지 컬럼과 테이블 논리명 갱신, 설명(MS_Description)은 그대로', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'테이블 논리명(수정)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'테이블 논리명(수정)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호(수정)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호(수정)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'품목번호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'품목번호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'대괄호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'대괄호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'수정된 컬럼 설명(갱신)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'수정된 컬럼 설명(갱신)'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [3L-c] 논리명 추출 쿼리: 도구가 1번 메뉴에서 논리명을 읽을 때 보내는 쿼리(se.MSSQL_LOGICAL_READ_SQL)를 그대로 실행 =====
CREATE TABLE #smoke_lg_read (object_id int NOT NULL, minor_id int NOT NULL, column_name nvarchar(128) NULL, logical_value nvarchar(4000) NULL);
GO
INSERT INTO #smoke_lg_read SELECT ep.major_id AS object_id, ep.minor_id AS minor_id, c.name AS column_name, CAST(ep.value AS nvarchar(4000)) AS logical_value FROM sys.extended_properties ep LEFT JOIN sys.columns c ON c.object_id = ep.major_id AND c.column_id = ep.minor_id WHERE ep.class = 1 AND ep.name = N'Logical_Name' AND (ep.minor_id = 0 OR c.column_id IS NOT NULL) ORDER BY ep.major_id, ep.minor_id;
GO

INSERT INTO #smoke_result SELECT N'3L-c. 논리명 읽기 쿼리: 테이블 논리명(minor_id 0)과 컬럼 논리명을 구분해서 값 그대로 읽고, 설명(MS_Description)이나 FK 속성은 읽지 않음', CASE WHEN EXISTS (SELECT 1 FROM #smoke_lg_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.minor_id = 0 AND r.column_name IS NULL AND r.logical_value COLLATE Latin1_General_BIN2 = N'테이블 논리명(수정)' COLLATE Latin1_General_BIN2) AND EXISTS (SELECT 1 FROM #smoke_lg_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.minor_id > 0 AND r.column_name COLLATE Latin1_General_BIN2 = N'order_id' COLLATE Latin1_General_BIN2 AND r.logical_value COLLATE Latin1_General_BIN2 = N'주문번호(수정)' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.logical_value) = DATALENGTH(N'주문번호(수정)')) AND EXISTS (SELECT 1 FROM #smoke_lg_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.minor_id > 0 AND r.column_name COLLATE Latin1_General_BIN2 = N'a]b' COLLATE Latin1_General_BIN2 AND r.logical_value COLLATE Latin1_General_BIN2 = N'대괄호' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.logical_value) = DATALENGTH(N'대괄호')) AND EXISTS (SELECT 1 FROM #smoke_lg_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.minor_id > 0 AND r.column_name COLLATE Latin1_General_BIN2 = N'it''s' COLLATE Latin1_General_BIN2 AND r.logical_value COLLATE Latin1_General_BIN2 = N'따옴표' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.logical_value) = DATALENGTH(N'따옴표')) AND EXISTS (SELECT 1 FROM #smoke_lg_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.minor_id > 0 AND r.column_name COLLATE Latin1_General_BIN2 = N'x y' COLLATE Latin1_General_BIN2 AND r.logical_value COLLATE Latin1_General_BIN2 = N'공백' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.logical_value) = DATALENGTH(N'공백')) AND EXISTS (SELECT 1 FROM #smoke_lg_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.minor_id > 0 AND r.column_name COLLATE Latin1_General_BIN2 = N'한글컬럼' COLLATE Latin1_General_BIN2 AND r.logical_value COLLATE Latin1_General_BIN2 = N'한글' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.logical_value) = DATALENGTH(N'한글')) AND EXISTS (SELECT 1 FROM #smoke_lg_read r WHERE r.object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND r.minor_id > 0 AND r.column_name COLLATE Latin1_General_BIN2 = N'item_no' COLLATE Latin1_General_BIN2 AND r.logical_value COLLATE Latin1_General_BIN2 = N'품목번호' COLLATE Latin1_General_BIN2 AND DATALENGTH(r.logical_value) = DATALENGTH(N'품목번호')) AND (SELECT COUNT(*) FROM #smoke_lg_read WHERE object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')) = 7 AND (SELECT COUNT(*) FROM #smoke_lg_read WHERE object_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent')) = 0 THEN N'PASS' ELSE N'FAIL' END;
GO

-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / Logical_Name(논리명) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- 논리명 삭제(테이블): zz_smoke_b67da9_child (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = 0
      AND ep.name = N'Logical_Name'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'테이블 논리명(수정)' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'Logical_Name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
GO

-- 논리명 삭제(컬럼): zz_smoke_b67da9_child.x y (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'Logical_Name'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'공백' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'Logical_Name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

-- 논리명 삭제(컬럼): zz_smoke_b67da9_child.a]b (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId')
      AND ep.name = N'Logical_Name'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'옛 값(다름)' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'Logical_Name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
GO

INSERT INTO #smoke_result SELECT N'3L-d. 논리명 조건부 삭제: 스냅샷과 같은 항목(컬럼 ''x y'', 테이블 논리명)은 지워지고(테이블 단위 삭제 포함), 스냅샷과 다른 항목(''a]b'')과 나머지는 그대로', CASE WHEN NOT EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = 0 AND ep.name = N'Logical_Name') AND NOT EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId') AND ep.name = N'Logical_Name') AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'대괄호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'대괄호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호(수정)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호(수정)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'수정된 컬럼 설명(갱신)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'수정된 컬럼 설명(갱신)'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- DBArt 설명(Description) 반영 SQL - 자동 생성
-- 물리적 구조는 변경하지 않으며, MS_Description / Logical_Name(논리명) Extended Property만 추가/갱신합니다.
-- 주의: 스키마는 config.ini [spec_export] mssql_schema('dbo')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.
-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.

USE [DBArt];
GO

-- 논리명 삭제(테이블): zz_smoke_b67da9_child (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = 0
      AND ep.name = N'Logical_Name'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'테이블 논리명(수정)' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'Logical_Name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child';
END
GO

-- 논리명 삭제(컬럼): zz_smoke_b67da9_child.x y (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'x y', 'ColumnId')
      AND ep.name = N'Logical_Name'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'공백' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'Logical_Name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'x y';
END
GO

-- 논리명 삭제(컬럼): zz_smoke_b67da9_child.a]b (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)
IF EXISTS (
    SELECT 1 FROM sys.extended_properties ep
    WHERE ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child')
      AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId')
      AND ep.name = N'Logical_Name'
      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'옛 값(다름)' COLLATE Latin1_General_BIN2
)
BEGIN
    EXEC sp_dropextendedproperty
        @name = N'Logical_Name',
        @level0type = N'SCHEMA', @level0name = N'dbo',
        @level1type = N'TABLE', @level1name = N'zz_smoke_b67da9_child',
        @level2type = N'COLUMN', @level2name = N'a]b';
END
GO

INSERT INTO #smoke_result SELECT N'3L-e. 멱등: 같은 논리명 삭제를 다시 실행해도 오류 없이 결과 동일(남은 논리명 그대로)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'a]b', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'대괄호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'대괄호'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'order_id', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'주문번호(수정)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'주문번호(수정)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'Logical_Name') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_child') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_child'), N'item_no', 'ColumnId') AND ep.name = N'Logical_Name' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'품목번호' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'품목번호'))) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [4] 구조/기존 데이터 불변 =====
INSERT INTO #smoke_result SELECT N'4a. 기존 속성이 그대로(네이티브 MS_Description, 다른 이름의 속성)', CASE WHEN ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'MS_Description' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'네이티브 설명(도구가 건드리면 안 됨)' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'네이티브 설명(도구가 건드리면 안 됨)'))) AND ((SELECT COUNT(*) FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'Other_Prop') = 1 AND EXISTS (SELECT 1 FROM sys.extended_properties ep WHERE ep.class = 1 AND ep.major_id = OBJECT_ID(N'dbo.zz_smoke_b67da9_parent') AND ep.minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), N'native_c', 'ColumnId') AND ep.name = N'Other_Prop' AND CONVERT(nvarchar(4000), ep.value) COLLATE Latin1_General_BIN2 = N'x' COLLATE Latin1_General_BIN2 AND DATALENGTH(CONVERT(nvarchar(4000), ep.value)) = DATALENGTH(N'x'))) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'4b. 물리 FOREIGN KEY 제약이 0개', CASE WHEN (SELECT COUNT(*) FROM sys.foreign_keys WHERE parent_object_id IN (OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), OBJECT_ID(N'dbo.zz_smoke_b67da9_child')) OR referenced_object_id IN (OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), OBJECT_ID(N'dbo.zz_smoke_b67da9_child'))) = 0 THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'4c. 테이블/컬럼 정의 그대로(이름, 순서, 형식, 길이, NULL 여부 지문 동일)', CASE WHEN (SELECT CHECKSUM_AGG(CHECKSUM(c.name, c.column_id, c.system_type_id, c.max_length, c.is_nullable)) FROM sys.columns c WHERE c.object_id IN (OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), OBJECT_ID(N'dbo.zz_smoke_b67da9_child'))) = (SELECT fp FROM #smoke_fp) THEN N'PASS' ELSE N'FAIL' END;
GO

INSERT INTO #smoke_result SELECT N'4d. 도구가 새 객체를 만들지 않음(테스트 테이블 2개와 그 하위 객체를 제외한 사용자 객체 개수가 시작할 때와 같음)', CASE WHEN (SELECT COUNT(*) FROM sys.objects WHERE is_ms_shipped = 0 AND name NOT IN (N'zz_smoke_b67da9_parent', N'zz_smoke_b67da9_child', N'zz_smoke_b67da9_vw') AND (parent_object_id = 0 OR parent_object_id NOT IN (OBJECT_ID(N'dbo.zz_smoke_b67da9_parent'), OBJECT_ID(N'dbo.zz_smoke_b67da9_child')))) = (SELECT n FROM #smoke_base) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== [정리] 테스트 테이블과 임시 뷰 삭제 (이 파일이 만든 테이블 2개와 뷰 1개뿐, 확장 속성은 객체와 함께 사라집니다) =====
IF OBJECT_ID(N'dbo.zz_smoke_b67da9_vw', N'V') IS NOT NULL DROP VIEW dbo.zz_smoke_b67da9_vw;
IF OBJECT_ID(N'dbo.zz_smoke_b67da9_child', N'U') IS NOT NULL DROP TABLE dbo.zz_smoke_b67da9_child;
IF OBJECT_ID(N'dbo.zz_smoke_b67da9_parent', N'U') IS NOT NULL DROP TABLE dbo.zz_smoke_b67da9_parent;
GO

INSERT INTO #smoke_result SELECT N'5. 정리 완료: 테스트 테이블이 없고, 사용자 객체 개수가 시작할 때와 같음', CASE WHEN OBJECT_ID(N'dbo.zz_smoke_b67da9_child', N'U') IS NULL AND OBJECT_ID(N'dbo.zz_smoke_b67da9_parent', N'U') IS NULL AND OBJECT_ID(N'dbo.zz_smoke_b67da9_vw', N'V') IS NULL AND (SELECT COUNT(*) FROM sys.objects WHERE is_ms_shipped = 0) = (SELECT n FROM #smoke_base) THEN N'PASS' ELSE N'FAIL' END;
GO

-- ===== 결과: 전부 PASS 여야 합니다 =====
SELECT status, COUNT(*) AS cnt FROM #smoke_result GROUP BY status;
SELECT name, status FROM #smoke_result ORDER BY name;

-- ===== 환경 정보 (FAIL이 있을 때 원인 파악용. 결과를 함께 알려주세요) =====
SELECT @@VERSION AS version, DB_NAME() AS db, CONVERT(nvarchar(128), DATABASEPROPERTYEX(DB_NAME(), 'Collation')) AS db_collation,
       CONVERT(nvarchar(128), SERVERPROPERTY('Edition')) AS edition, CONVERT(nvarchar(128), SERVERPROPERTY('ProductVersion')) AS product_version;
GO
DROP TABLE #smoke_result;
DROP TABLE #smoke_base;
DROP TABLE #smoke_fp;
DROP TABLE #smoke_fk_read;
DROP TABLE #smoke_cols;
DROP TABLE #smoke_reset_tables;
DROP TABLE #smoke_tt;
DROP TABLE #smoke_tcd;
DROP TABLE #smoke_lg_read;
DROP TABLE #smoke_vfk_read;
DROP TABLE #smoke_vreset;
GO
