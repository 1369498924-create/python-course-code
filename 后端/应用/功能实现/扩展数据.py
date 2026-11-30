"""扩展功能共用的表结构与字段迁移

所有建表/加字段都设计成幂等操作：服务每次启动都可以安全执行，
不会覆盖已有数据。新增功能统一放在这里，避免每个接口各建一套表。
"""
from __future__ import annotations

from ..数据库连接.连接 import execute, one


def 有字段(表: str, 字段: str) -> bool:
    row = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = :t AND column_name = :c",
        {"t": 表, "c": 字段},
    )
    return bool(row and row["c"])


def 添加字段(表: str, 字段: str, 类型: str) -> None:
    if not 有字段(表, 字段):
        execute(f"ALTER TABLE {表} ADD COLUMN {字段} {类型}")


def 有索引(表: str, 索引: str) -> bool:
    row = one(
        "SELECT COUNT(*) AS c FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = :t AND index_name = :i",
        {"t": 表, "i": 索引},
    )
    return bool(row and row["c"])


def 添加唯一索引(表: str, 索引: str, 字段: str) -> None:
    if not 有索引(表, 索引):
        execute(f"ALTER TABLE {表} ADD UNIQUE KEY {索引} ({字段})")


def 初始化扩展表() -> None:
    # 账号扩展：微信绑定、找回密码、最后登录
    添加字段("users", "wechat_openid", "VARCHAR(64) NULL")
    添加字段("users", "wechat_unionid", "VARCHAR(64) NULL")
    添加字段("users", "password_reset_code", "VARCHAR(255) NULL")
    添加字段("users", "password_reset_expires", "DATETIME NULL")
    添加字段("users", "password_reset_attempts", "INT DEFAULT 0")
    添加字段("users", "last_login_at", "DATETIME NULL")
    添加字段("users", "account_status", "VARCHAR(16) DEFAULT 'active'")
    添加唯一索引("users", "uk_users_wechat_openid", "wechat_openid")

    # 评论支持楼中楼
    添加字段("community_comments", "parent_id", "INT NULL")

    execute("""
        CREATE TABLE IF NOT EXISTS community_notifications (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            type VARCHAR(24) NOT NULL,
            actor_id INT NULL,
            post_id INT NULL,
            comment_id INT NULL,
            content VARCHAR(500) DEFAULT '',
            is_read TINYINT DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_notice_user (user_id, is_read, created_at),
            INDEX idx_notice_post (post_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS community_reports (
            id INT AUTO_INCREMENT PRIMARY KEY,
            reporter_id INT NOT NULL,
            target_type VARCHAR(16) NOT NULL DEFAULT 'post',
            target_id INT NOT NULL,
            reason VARCHAR(300) DEFAULT '',
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            handled_by INT NULL,
            handled_at DATETIME NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_report_status (status, created_at),
            INDEX idx_report_target (target_type, target_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS recognition_history (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            image_url VARCHAR(255) DEFAULT '',
            predicted_name VARCHAR(100) DEFAULT '',
            corrected_name VARCHAR(100) DEFAULT '',
            confidence DECIMAL(8,2) DEFAULT 0,
            nutrition_json TEXT,
            meal_record_id INT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_recognition_user (user_id, created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS favorite_dishes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            dish_name VARCHAR(100) NOT NULL,
            calories INT DEFAULT 0,
            protein DECIMAL(10,1) DEFAULT 0,
            carbs DECIMAL(10,1) DEFAULT 0,
            fat DECIMAL(10,1) DEFAULT 0,
            fiber DECIMAL(10,1) DEFAULT 0,
            sodium DECIMAL(10,1) DEFAULT 0,
            price DECIMAL(10,1) DEFAULT 0,
            source VARCHAR(24) DEFAULT 'manual',
            use_count INT DEFAULT 0,
            last_used_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uk_favorite_user_dish (user_id, dish_name),
            INDEX idx_favorite_user (user_id, last_used_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS diet_plans (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            plan_date DATE NOT NULL,
            meal_type VARCHAR(16) NOT NULL,
            items_json TEXT,
            total_calories INT DEFAULT 0,
            total_price DECIMAL(10,1) DEFAULT 0,
            status VARCHAR(16) DEFAULT 'suggested',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uk_diet_plan_user_date_meal (user_id, plan_date, meal_type),
            INDEX idx_diet_plan_user_date (user_id, plan_date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS notification_subscriptions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            template_id VARCHAR(80) NOT NULL,
            scene VARCHAR(24) NOT NULL DEFAULT 'general',
            accepted TINYINT DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            expires_at DATETIME NULL,
            UNIQUE KEY uk_notice_sub (user_id, template_id, scene)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS notification_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            template_id VARCHAR(80) DEFAULT '',
            scene VARCHAR(24) DEFAULT '',
            status VARCHAR(16) DEFAULT 'pending',
            error VARCHAR(500) DEFAULT '',
            payload_json TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_notice_log_user (user_id, created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS admin_audit_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            action VARCHAR(48) NOT NULL,
            target VARCHAR(120) DEFAULT '',
            detail VARCHAR(500) DEFAULT '',
            operator VARCHAR(64) DEFAULT 'admin',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_audit_time (created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS barcode_products (
            barcode VARCHAR(40) PRIMARY KEY,
            product_name VARCHAR(160) DEFAULT '',
            brand VARCHAR(120) DEFAULT '',
            nutrition_json TEXT,
            image_url VARCHAR(255) DEFAULT '',
            source VARCHAR(32) DEFAULT 'openfoodfacts',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
