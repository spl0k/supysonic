CREATE TABLE IF NOT EXISTS local_credentials (
    user_id CHAR(32) PRIMARY KEY REFERENCES user(id),
    password VARCHAR(256) NOT NULL
) DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
INSERT INTO local_credentials (user_id, password) SELECT id, password FROM user;
ALTER TABLE user ADD COLUMN source VARCHAR(32) NOT NULL DEFAULT 'local';
ALTER TABLE user DROP COLUMN password;
CREATE UNIQUE INDEX index_user_name ON user(name);
