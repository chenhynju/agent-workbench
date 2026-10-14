CREATE TYPE "UsageStatus" AS ENUM ('PENDING', 'SUCCEEDED', 'FAILED', 'UNKNOWN');
ALTER TABLE "ai_usage_record"
  ADD COLUMN "status" "UsageStatus" NOT NULL DEFAULT 'SUCCEEDED',
  ADD COLUMN "reserved_tokens" BIGINT NOT NULL DEFAULT 0,
  ADD COLUMN "usage_estimated" BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN "error" TEXT,
  ADD COLUMN "completed_at" TIMESTAMP(3);
UPDATE "ai_usage_record" SET "status" = 'FAILED' WHERE NOT "success";
UPDATE "ai_usage_record" SET "completed_at" = "created_at";
CREATE INDEX "ai_usage_record_organization_id_status_idx" ON "ai_usage_record"("organization_id", "status");

-- Hash-scoped lookup is SELECT-only; ordinary reads/writes keep tenant isolation.
DROP POLICY IF EXISTS "ai_api_key_hash_lookup" ON "ai_api_key";
CREATE POLICY "ai_api_key_hash_lookup" ON "ai_api_key" FOR SELECT
  USING (key_hash = NULLIF(current_setting('app.api_key_hash', true), '')
    AND status = 'ACTIVE' AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP));

-- Upgrade existing role grants without running the destructive demo seed.
INSERT INTO "sys_menu" ("id", "menu_name", "type", "order_num", "perms")
VALUES ('btn_org_edit', '修改组织名称', 'BUTTON', 5, 'org:edit')
ON CONFLICT ("id") DO NOTHING;
INSERT INTO "sys_role_menu" ("role_id", "menu_id")
SELECT "id", 'btn_org_edit' FROM "sys_role" WHERE "role_key" IN ('OWNER', 'ADMIN')
ON CONFLICT DO NOTHING;
