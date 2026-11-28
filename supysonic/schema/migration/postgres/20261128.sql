CREATE TABLE IF NOT EXISTS local_credentials (
    user_id UUID PRIMARY KEY REFERENCES "user",
    password VARCHAR(256) NOT NULL
);
INSERT INTO local_credentials (user_id, password) SELECT id, password FROM "user";
ALTER TABLE "user" ADD COLUMN source VARCHAR(32) NOT NULL DEFAULT 'local';
ALTER TABLE "user" DROP COLUMN password;
CREATE UNIQUE INDEX IF NOT EXISTS index_user_name ON "user"(name);
