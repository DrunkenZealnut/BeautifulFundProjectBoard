-- F-18: withholding tax and employee social-insurance amounts per execution.
-- Adds nullable columns only; existing rows and amounts are not changed.
BEGIN;
ALTER TABLE bf.budget_executions
 ADD COLUMN IF NOT EXISTS income_type text,
 ADD COLUMN IF NOT EXISTS gross_amount integer,
 ADD COLUMN IF NOT EXISTS income_tax integer,
 ADD COLUMN IF NOT EXISTS local_tax integer,
 ADD COLUMN IF NOT EXISTS insurance_employee integer,
 ADD COLUMN IF NOT EXISTS work_days smallint;

DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='budget_executions_tax_check' AND conrelid='bf.budget_executions'::regclass) THEN
  ALTER TABLE bf.budget_executions ADD CONSTRAINT budget_executions_tax_check CHECK(
   (income_type IS NULL OR income_type IN ('earned','daily','other','business'))
   AND (gross_amount IS NULL OR gross_amount>=0) AND (income_tax IS NULL OR income_tax>=0)
   AND (local_tax IS NULL OR local_tax>=0) AND (insurance_employee IS NULL OR insurance_employee>=0)
   AND (work_days IS NULL OR work_days>0));
 END IF;
END $$;

COMMENT ON COLUMN bf.budget_executions.income_type IS 'earned 근로 | daily 일용근로 | other 기타 | business 사업 소득';
COMMENT ON COLUMN bf.budget_executions.gross_amount IS '세전 지급총액. amount(통장 출금액)는 바꾸지 않는다';
COMMENT ON COLUMN bf.budget_executions.insurance_employee IS '급여에서 공제할 사회보험 근로자부담분';

-- Environments that already ran 202610070002 get the same staff allowlist and capability flag.
DO $$ BEGIN
 IF to_regprocedure('bf.guard_execution_fields()') IS NOT NULL THEN
  EXECUTE $f$
CREATE OR REPLACE FUNCTION bf.guard_execution_fields() RETURNS trigger LANGUAGE plpgsql SET search_path='' AS $g$
BEGIN
 IF bf.active_role()='staff' THEN
  IF TG_OP='INSERT' THEN
   IF NEW.status<>'pending' OR NEW.created_by IS DISTINCT FROM bf.active_user_id()
    OR NEW.approved_by IS NOT NULL OR NEW.approved_at IS NOT NULL THEN
    RAISE EXCEPTION 'Execution fields forbidden' USING ERRCODE='42501'; END IF;
  ELSE
   IF OLD.status<>'pending' OR OLD.created_by IS DISTINCT FROM bf.active_user_id()
    OR (to_jsonb(NEW)-ARRAY['description','amount','payment_method','execution_date','recipient','notes',
     'subcategory_id','subcategory_name','category_name','budget_item_id','budget_item_name','type','updated_at',
     'income_type','gross_amount','income_tax','local_tax','insurance_employee','work_days'])
     IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['description','amount','payment_method','execution_date','recipient','notes',
     'subcategory_id','subcategory_name','category_name','budget_item_id','budget_item_name','type','updated_at',
     'income_type','gross_amount','income_tax','local_tax','insurance_employee','work_days']) THEN
    RAISE EXCEPTION 'Execution fields forbidden' USING ERRCODE='42501'; END IF;
  END IF;
 END IF;
 RETURN NEW;
END $g$;
  $f$;
 END IF;
 IF to_regprocedure('bf.app_capabilities()') IS NOT NULL THEN
  EXECUTE $f$
CREATE OR REPLACE FUNCTION bf.app_capabilities() RETURNS jsonb
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $g$
 SELECT CASE WHEN bf.active_user_id() IS NULL THEN NULL ELSE jsonb_build_object(
  'comment_shape',CASE WHEN EXISTS(SELECT 1 FROM information_schema.columns
    WHERE table_schema='bf' AND table_name='comments' AND column_name='parent_type') THEN 'typed_parent' ELSE 'foreign_keys' END,
  'comment_author_name',EXISTS(SELECT 1 FROM information_schema.columns
    WHERE table_schema='bf' AND table_name='comments' AND column_name='author_name'),
  'execution_tax',EXISTS(SELECT 1 FROM information_schema.columns
    WHERE table_schema='bf' AND table_name='budget_executions' AND column_name='income_type')) END
$g$;
  $f$;
 END IF;
END $$;
COMMIT;
