CREATE TABLE "wb_calendar_connection" (
 "id" TEXT PRIMARY KEY, "organization_id" TEXT NOT NULL, "user_id" TEXT NOT NULL,
 "encrypted_token" TEXT NOT NULL, "updated_at" TIMESTAMP(3) NOT NULL,
 CONSTRAINT "wb_calendar_connection_org_fk" FOREIGN KEY (organization_id) REFERENCES org_organization(id),
 CONSTRAINT "wb_calendar_connection_user_fk" FOREIGN KEY (user_id) REFERENCES sys_user(id)
);
CREATE UNIQUE INDEX "wb_calendar_connection_organization_id_user_id_key" ON "wb_calendar_connection"(organization_id,user_id);
CREATE TABLE "wb_calendar_action" (
 "id" TEXT PRIMARY KEY, "organization_id" TEXT NOT NULL, "user_id" TEXT NOT NULL,
 "parameter_hash" TEXT NOT NULL, "payload" TEXT NOT NULL, "status" TEXT NOT NULL DEFAULT 'dispatching',
 "receipt" TEXT, "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CONSTRAINT "wb_calendar_action_org_fk" FOREIGN KEY (organization_id) REFERENCES org_organization(id),
 CONSTRAINT "wb_calendar_action_user_fk" FOREIGN KEY (user_id) REFERENCES sys_user(id)
);
CREATE INDEX "wb_calendar_action_organization_id_user_id_idx" ON "wb_calendar_action"(organization_id,user_id);
