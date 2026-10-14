-- CreateEnum
CREATE TYPE "CommonStatus" AS ENUM ('NORMAL', 'DISABLED');

-- CreateEnum
CREATE TYPE "ShowHide" AS ENUM ('SHOW', 'HIDE');

-- CreateEnum
CREATE TYPE "MenuType" AS ENUM ('DIR', 'MENU', 'BUTTON');

-- CreateEnum
CREATE TYPE "DataScope" AS ENUM ('ALL', 'SELF');

-- CreateEnum
CREATE TYPE "OAuthProvider" AS ENUM ('GOOGLE', 'GITHUB');

-- CreateEnum
CREATE TYPE "OrgStatus" AS ENUM ('ACTIVE', 'SUSPENDED');

-- CreateEnum
CREATE TYPE "MemberStatus" AS ENUM ('ACTIVE', 'SUSPENDED', 'REMOVED');

-- CreateEnum
CREATE TYPE "InviteStatus" AS ENUM ('PENDING', 'ACCEPTED', 'REVOKED', 'EXPIRED');

-- CreateEnum
CREATE TYPE "ApiKeyStatus" AS ENUM ('ACTIVE', 'REVOKED');

-- CreateEnum
CREATE TYPE "AiProtocol" AS ENUM ('OPENAI');

-- CreateEnum
CREATE TYPE "ChatRole" AS ENUM ('SYSTEM', 'USER', 'ASSISTANT');

-- CreateTable
CREATE TABLE "sys_user" (
    "id" TEXT NOT NULL,
    "email" TEXT NOT NULL,
    "password_hash" TEXT,
    "name" TEXT NOT NULL,
    "avatar_url" TEXT,
    "status" "CommonStatus" NOT NULL DEFAULT 'NORMAL',
    "is_platform_admin" BOOLEAN NOT NULL DEFAULT false,
    "email_verified_at" TIMESTAMP(3),
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "sys_user_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_user_oauth" (
    "id" TEXT NOT NULL,
    "user_id" TEXT NOT NULL,
    "provider" "OAuthProvider" NOT NULL,
    "provider_user_id" TEXT NOT NULL,
    "access_token" TEXT,
    "refresh_token" TEXT,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "sys_user_oauth_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_email_verification_token" (
    "id" TEXT NOT NULL,
    "user_id" TEXT NOT NULL,
    "token_hash" TEXT NOT NULL,
    "expires_at" TIMESTAMP(3) NOT NULL,
    "consumed_at" TIMESTAMP(3),
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "sys_email_verification_token_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_password_reset_token" (
    "id" TEXT NOT NULL,
    "user_id" TEXT NOT NULL,
    "token_hash" TEXT NOT NULL,
    "expires_at" TIMESTAMP(3) NOT NULL,
    "consumed_at" TIMESTAMP(3),
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "sys_password_reset_token_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "org_organization" (
    "id" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "slug" TEXT NOT NULL,
    "status" "OrgStatus" NOT NULL DEFAULT 'ACTIVE',
    "monthly_token_quota" BIGINT NOT NULL DEFAULT 0,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "org_organization_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "org_membership" (
    "id" TEXT NOT NULL,
    "organization_id" TEXT NOT NULL,
    "user_id" TEXT NOT NULL,
    "status" "MemberStatus" NOT NULL DEFAULT 'ACTIVE',
    "joined_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "org_membership_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_menu" (
    "id" TEXT NOT NULL,
    "parent_id" TEXT,
    "menu_name" TEXT NOT NULL,
    "type" "MenuType" NOT NULL DEFAULT 'MENU',
    "order_num" INTEGER NOT NULL DEFAULT 0,
    "path" TEXT,
    "component" TEXT,
    "query" TEXT,
    "route_name" TEXT,
    "is_frame" BOOLEAN NOT NULL DEFAULT false,
    "is_cache" BOOLEAN NOT NULL DEFAULT false,
    "visible" "ShowHide" NOT NULL DEFAULT 'SHOW',
    "status" "CommonStatus" NOT NULL DEFAULT 'NORMAL',
    "perms" TEXT,
    "icon" TEXT DEFAULT '#',
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "sys_menu_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_role" (
    "id" TEXT NOT NULL,
    "organization_id" TEXT,
    "name" TEXT NOT NULL,
    "role_key" TEXT NOT NULL,
    "sort" INTEGER NOT NULL DEFAULT 0,
    "data_scope" "DataScope" NOT NULL DEFAULT 'SELF',
    "status" "CommonStatus" NOT NULL DEFAULT 'NORMAL',
    "remark" TEXT,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "sys_role_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_role_menu" (
    "role_id" TEXT NOT NULL,
    "menu_id" TEXT NOT NULL,

    CONSTRAINT "sys_role_menu_pkey" PRIMARY KEY ("role_id","menu_id")
);

-- CreateTable
CREATE TABLE "org_membership_role" (
    "membership_id" TEXT NOT NULL,
    "role_id" TEXT NOT NULL,

    CONSTRAINT "org_membership_role_pkey" PRIMARY KEY ("membership_id","role_id")
);

-- CreateTable
CREATE TABLE "org_invitation" (
    "id" TEXT NOT NULL,
    "organization_id" TEXT NOT NULL,
    "email" TEXT NOT NULL,
    "role_id" TEXT NOT NULL,
    "token_hash" TEXT NOT NULL,
    "expires_at" TIMESTAMP(3) NOT NULL,
    "status" "InviteStatus" NOT NULL DEFAULT 'PENDING',
    "invited_by" TEXT NOT NULL,
    "accepted_by" TEXT,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "accepted_at" TIMESTAMP(3),

    CONSTRAINT "org_invitation_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ai_api_key" (
    "id" TEXT NOT NULL,
    "organization_id" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "key_prefix" TEXT NOT NULL,
    "key_hash" TEXT NOT NULL,
    "status" "ApiKeyStatus" NOT NULL DEFAULT 'ACTIVE',
    "last_used_at" TIMESTAMP(3),
    "expires_at" TIMESTAMP(3),
    "created_by" TEXT NOT NULL,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "revoked_at" TIMESTAMP(3),

    CONSTRAINT "ai_api_key_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ai_provider" (
    "id" TEXT NOT NULL,
    "slug" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "protocol" "AiProtocol" NOT NULL DEFAULT 'OPENAI',
    "base_url" TEXT NOT NULL,
    "env_key" TEXT NOT NULL,
    "sort" INTEGER NOT NULL DEFAULT 0,
    "status" "CommonStatus" NOT NULL DEFAULT 'NORMAL',
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ai_provider_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ai_model" (
    "id" TEXT NOT NULL,
    "provider_id" TEXT NOT NULL,
    "slug" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "context_window" INTEGER NOT NULL,
    "max_output_tokens" INTEGER NOT NULL DEFAULT 4096,
    "price_per_mtok_in" DECIMAL(12,4),
    "price_per_mtok_out" DECIMAL(12,4),
    "sort" INTEGER NOT NULL DEFAULT 0,
    "status" "CommonStatus" NOT NULL DEFAULT 'NORMAL',

    CONSTRAINT "ai_model_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ai_chat_session" (
    "id" TEXT NOT NULL,
    "organization_id" TEXT NOT NULL,
    "user_id" TEXT NOT NULL,
    "title" TEXT NOT NULL,
    "model_id" TEXT NOT NULL,
    "last_message_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ai_chat_session_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ai_chat_message" (
    "id" TEXT NOT NULL,
    "session_id" TEXT NOT NULL,
    "role" "ChatRole" NOT NULL,
    "content" TEXT NOT NULL,
    "tokens_in" INTEGER,
    "tokens_out" INTEGER,
    "latency_ms" INTEGER,
    "error" TEXT,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ai_chat_message_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ai_usage_record" (
    "id" TEXT NOT NULL,
    "organization_id" TEXT NOT NULL,
    "user_id" TEXT NOT NULL,
    "session_id" TEXT,
    "provider_slug" TEXT NOT NULL,
    "model_slug" TEXT NOT NULL,
    "tokens_in" INTEGER NOT NULL,
    "tokens_out" INTEGER NOT NULL,
    "cost" DECIMAL(14,8),
    "success" BOOLEAN NOT NULL DEFAULT true,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ai_usage_record_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_oper_log" (
    "id" TEXT NOT NULL,
    "organization_id" TEXT NOT NULL,
    "actor_id" TEXT,
    "title" TEXT NOT NULL,
    "business_type" INTEGER NOT NULL DEFAULT 0,
    "method" TEXT,
    "request_method" TEXT,
    "action" TEXT NOT NULL,
    "resource_type" TEXT NOT NULL,
    "resource_id" TEXT,
    "before_value" JSONB,
    "after_value" JSONB,
    "trace_id" TEXT NOT NULL,
    "ip" TEXT,
    "status" INTEGER NOT NULL DEFAULT 0,
    "cost_time" INTEGER NOT NULL DEFAULT 0,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "sys_oper_log_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "sys_outbox" (
    "id" TEXT NOT NULL,
    "aggregate_type" TEXT NOT NULL,
    "aggregate_id" TEXT NOT NULL,
    "event_type" TEXT NOT NULL,
    "payload" JSONB NOT NULL,
    "status" INTEGER NOT NULL DEFAULT 0,
    "attempts" INTEGER NOT NULL DEFAULT 0,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "processed_at" TIMESTAMP(3),

    CONSTRAINT "sys_outbox_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "sys_user_email_key" ON "sys_user"("email");

-- CreateIndex
CREATE UNIQUE INDEX "sys_user_oauth_provider_provider_user_id_key" ON "sys_user_oauth"("provider", "provider_user_id");

-- CreateIndex
CREATE UNIQUE INDEX "sys_email_verification_token_token_hash_key" ON "sys_email_verification_token"("token_hash");

-- CreateIndex
CREATE INDEX "sys_email_verification_token_user_id_idx" ON "sys_email_verification_token"("user_id");

-- CreateIndex
CREATE UNIQUE INDEX "sys_password_reset_token_token_hash_key" ON "sys_password_reset_token"("token_hash");

-- CreateIndex
CREATE INDEX "sys_password_reset_token_user_id_idx" ON "sys_password_reset_token"("user_id");

-- CreateIndex
CREATE UNIQUE INDEX "org_organization_slug_key" ON "org_organization"("slug");

-- CreateIndex
CREATE INDEX "org_membership_organization_id_status_idx" ON "org_membership"("organization_id", "status");

-- CreateIndex
CREATE UNIQUE INDEX "org_membership_organization_id_user_id_key" ON "org_membership"("organization_id", "user_id");

-- CreateIndex
CREATE INDEX "sys_menu_parent_id_idx" ON "sys_menu"("parent_id");

-- CreateIndex
CREATE UNIQUE INDEX "sys_role_organization_id_role_key_key" ON "sys_role"("organization_id", "role_key");

-- CreateIndex
CREATE INDEX "org_membership_role_role_id_idx" ON "org_membership_role"("role_id");

-- CreateIndex
CREATE UNIQUE INDEX "org_invitation_token_hash_key" ON "org_invitation"("token_hash");

-- CreateIndex
CREATE INDEX "org_invitation_organization_id_email_idx" ON "org_invitation"("organization_id", "email");

-- CreateIndex
CREATE UNIQUE INDEX "ai_api_key_key_hash_key" ON "ai_api_key"("key_hash");

-- CreateIndex
CREATE INDEX "ai_api_key_organization_id_status_idx" ON "ai_api_key"("organization_id", "status");

-- CreateIndex
CREATE UNIQUE INDEX "ai_provider_slug_key" ON "ai_provider"("slug");

-- CreateIndex
CREATE UNIQUE INDEX "ai_model_slug_key" ON "ai_model"("slug");

-- CreateIndex
CREATE INDEX "ai_model_provider_id_idx" ON "ai_model"("provider_id");

-- CreateIndex
CREATE INDEX "ai_chat_session_organization_id_user_id_last_message_at_idx" ON "ai_chat_session"("organization_id", "user_id", "last_message_at" DESC);

-- CreateIndex
CREATE INDEX "ai_chat_message_session_id_created_at_idx" ON "ai_chat_message"("session_id", "created_at");

-- CreateIndex
CREATE INDEX "ai_usage_record_organization_id_created_at_idx" ON "ai_usage_record"("organization_id", "created_at");

-- CreateIndex
CREATE INDEX "ai_usage_record_organization_id_model_slug_idx" ON "ai_usage_record"("organization_id", "model_slug");

-- CreateIndex
CREATE INDEX "sys_oper_log_organization_id_created_at_idx" ON "sys_oper_log"("organization_id", "created_at");

-- CreateIndex
CREATE INDEX "sys_oper_log_resource_type_resource_id_idx" ON "sys_oper_log"("resource_type", "resource_id");

-- CreateIndex
CREATE INDEX "sys_outbox_status_created_at_idx" ON "sys_outbox"("status", "created_at");

-- AddForeignKey
ALTER TABLE "sys_user_oauth" ADD CONSTRAINT "sys_user_oauth_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "sys_user"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_email_verification_token" ADD CONSTRAINT "sys_email_verification_token_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "sys_user"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_password_reset_token" ADD CONSTRAINT "sys_password_reset_token_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "sys_user"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_membership" ADD CONSTRAINT "org_membership_organization_id_fkey" FOREIGN KEY ("organization_id") REFERENCES "org_organization"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_membership" ADD CONSTRAINT "org_membership_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "sys_user"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_menu" ADD CONSTRAINT "sys_menu_parent_id_fkey" FOREIGN KEY ("parent_id") REFERENCES "sys_menu"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_role" ADD CONSTRAINT "sys_role_organization_id_fkey" FOREIGN KEY ("organization_id") REFERENCES "org_organization"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_role_menu" ADD CONSTRAINT "sys_role_menu_role_id_fkey" FOREIGN KEY ("role_id") REFERENCES "sys_role"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_role_menu" ADD CONSTRAINT "sys_role_menu_menu_id_fkey" FOREIGN KEY ("menu_id") REFERENCES "sys_menu"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_membership_role" ADD CONSTRAINT "org_membership_role_membership_id_fkey" FOREIGN KEY ("membership_id") REFERENCES "org_membership"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_membership_role" ADD CONSTRAINT "org_membership_role_role_id_fkey" FOREIGN KEY ("role_id") REFERENCES "sys_role"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_invitation" ADD CONSTRAINT "org_invitation_organization_id_fkey" FOREIGN KEY ("organization_id") REFERENCES "org_organization"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_invitation" ADD CONSTRAINT "org_invitation_role_id_fkey" FOREIGN KEY ("role_id") REFERENCES "sys_role"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_invitation" ADD CONSTRAINT "org_invitation_invited_by_fkey" FOREIGN KEY ("invited_by") REFERENCES "sys_user"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "org_invitation" ADD CONSTRAINT "org_invitation_accepted_by_fkey" FOREIGN KEY ("accepted_by") REFERENCES "sys_user"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_api_key" ADD CONSTRAINT "ai_api_key_organization_id_fkey" FOREIGN KEY ("organization_id") REFERENCES "org_organization"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_model" ADD CONSTRAINT "ai_model_provider_id_fkey" FOREIGN KEY ("provider_id") REFERENCES "ai_provider"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_chat_session" ADD CONSTRAINT "ai_chat_session_organization_id_fkey" FOREIGN KEY ("organization_id") REFERENCES "org_organization"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_chat_session" ADD CONSTRAINT "ai_chat_session_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "sys_user"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_chat_session" ADD CONSTRAINT "ai_chat_session_model_id_fkey" FOREIGN KEY ("model_id") REFERENCES "ai_model"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_chat_message" ADD CONSTRAINT "ai_chat_message_session_id_fkey" FOREIGN KEY ("session_id") REFERENCES "ai_chat_session"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_usage_record" ADD CONSTRAINT "ai_usage_record_organization_id_fkey" FOREIGN KEY ("organization_id") REFERENCES "org_organization"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_usage_record" ADD CONSTRAINT "ai_usage_record_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "sys_user"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ai_usage_record" ADD CONSTRAINT "ai_usage_record_session_id_fkey" FOREIGN KEY ("session_id") REFERENCES "ai_chat_session"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_oper_log" ADD CONSTRAINT "sys_oper_log_organization_id_fkey" FOREIGN KEY ("organization_id") REFERENCES "org_organization"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "sys_oper_log" ADD CONSTRAINT "sys_oper_log_actor_id_fkey" FOREIGN KEY ("actor_id") REFERENCES "sys_user"("id") ON DELETE SET NULL ON UPDATE CASCADE;
