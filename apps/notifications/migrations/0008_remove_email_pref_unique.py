from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('notifications', '0007_remove_email_pref_unique'),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE TABLE "notifications_notificationsettings_new" (
                    "id" SERIAL PRIMARY KEY,
                    "email_enabled" boolean NOT NULL,
                    "telegram_enabled" boolean NOT NULL,
                    "telegram_chat_id" varchar(100) NULL,
                    "created_at" timestamp NOT NULL,
                    "updated_at" timestamp NOT NULL,
                    "user_id" bigint NOT NULL UNIQUE REFERENCES "users_customuser" ("id") DEFERRABLE INITIALLY DEFERRED,
                    "phone_number" varchar(20) NULL,
                    "sms_enabled" boolean NOT NULL,
                    "whatsapp_enabled" boolean NOT NULL,
                    "email_notification_preferences_id" bigint NULL REFERENCES "notifications_emailpreference" ("id") DEFERRABLE INITIALLY DEFERRED
                );
                INSERT INTO "notifications_notificationsettings_new" 
                SELECT * FROM "notifications_notificationsettings";
                DROP TABLE "notifications_notificationsettings";
                ALTER TABLE "notifications_notificationsettings_new" 
                RENAME TO "notifications_notificationsettings";
            """,
            reverse_sql=migrations.RunSQL.noop
        ),
    ]