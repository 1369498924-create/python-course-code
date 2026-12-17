"""扩展功能共用的表结构与字段迁移

所有建表/加字段都设计成幂等操作：服务每次启动都可以安全执行，
不会覆盖已有数据。新增功能统一放在这里，避免每个接口各建一套表。
"""
from __future__ import annotations

from ..数据库连接.连接 import execute, one


def 有字段(表: str, 字段: str) -> bool:
    """查 information_schema 判断某表有没有某列，老库升级前的探测。"""
    row = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = :t AND column_name = :c",
        {"t": 表, "c": 字段},
    )
    return bool(row and row["c"])


def 添加字段(表: str, 字段: str, 类型: str) -> None:
    """只在该列不存在时执行 ALTER TABLE ADD COLUMN，保证重复启动不报错。"""
    if not 有字段(表, 字段):
        execute(f"ALTER TABLE `{表}` ADD COLUMN {字段} {类型}")


def 有索引(表: str, 索引: str) -> bool:
    """查某表有没有某个索引，避免重复创建。"""
    row = one(
        "SELECT COUNT(*) AS c FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = :t AND index_name = :i",
        {"t": 表, "i": 索引},
    )
    return bool(row and row["c"])


def 添加唯一索引(表: str, 索引: str, 字段: str) -> None:
    """按需给某列加唯一索引，重复执行不会报错。"""
    if not 有索引(表, 索引):
        execute(f"ALTER TABLE `{表}` ADD UNIQUE KEY {索引} ({字段})")


def 记录用户动态(user_id: int, action: str, target: str = "", detail: str = "",
                path: str = "", method: str = "", ip: str = "") -> None:
    """记录一条用户行为；日志失败绝不能影响业务请求。"""
    # 方法：动态流水：把关键操作写进用户动态表（谁、什么时候、做了什么），供后台审计与访客统计。
    if not user_id:
        return
    try:
        execute("""
            INSERT INTO `用户操作日志`
                (user_id, action, target, detail, path, method, ip)
            VALUES (:uid, :action, :target, :detail, :path, :method, :ip)
        """, {
            "uid": int(user_id), "action": (action or "操作")[:64],
            "target": (target or "")[:160], "detail": (detail or "")[:400],
            "path": (path or "")[:160], "method": (method or "")[:8],
            "ip": (ip or "")[:64],
        })
    except Exception:
        pass


def 初始化扩展表() -> None:
    ##### 账号扩展：微信绑定、找回密码、最后登录 #####
    """建扩展表（用户操作日志等）并补齐老库缺的列和索引，主程序启动时调用一次。"""
    添加字段("用户账号", "wechat_openid", "VARCHAR(64) NULL")
    添加字段("用户账号", "wechat_unionid", "VARCHAR(64) NULL")
    添加字段("用户账号", "password_reset_code", "VARCHAR(255) NULL")
    添加字段("用户账号", "password_reset_expires", "DATETIME NULL")
    添加字段("用户账号", "password_reset_attempts", "INT DEFAULT 0")
    添加字段("用户账号", "last_login_at", "DATETIME NULL")
    添加字段("用户账号", "last_seen_at", "DATETIME NULL")
    添加字段("用户账号", "account_status", "VARCHAR(16) DEFAULT 'active'")
    添加唯一索引("用户账号", "uk_users_wechat_openid", "wechat_openid")

    ##### 账号治理：禁言、私信封禁、封号原因 #####
    # mute_until 为空表示未禁言；禁言到期后靠 NOW() 比较自动失效，不需要定时任务
    添加字段("用户账号", "mute_until", "DATETIME NULL")
    添加字段("用户账号", "mute_reason", "VARCHAR(200) DEFAULT ''")
    添加字段("用户账号", "dm_ban", "TINYINT DEFAULT 0")
    添加字段("用户账号", "dm_ban_until", "DATETIME NULL")
    添加字段("用户账号", "dm_ban_reason", "VARCHAR(200) DEFAULT ''")
    添加字段("用户账号", "status_reason", "VARCHAR(200) DEFAULT ''")

    # 历史账号没有 last_login_at 时，用注册时间兜底；注册即登录，口径可解释。
    execute("UPDATE `用户账号` SET last_login_at = created_at WHERE last_login_at IS NULL")
    execute("UPDATE `用户账号` SET last_seen_at = COALESCE(last_login_at, created_at) WHERE last_seen_at IS NULL")

    execute("""
        CREATE TABLE IF NOT EXISTS `用户操作日志` (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            action VARCHAR(64) NOT NULL,
            target VARCHAR(160) DEFAULT '',
            detail VARCHAR(400) DEFAULT '',
            path VARCHAR(160) DEFAULT '',
            method VARCHAR(8) DEFAULT '',
            ip VARCHAR(64) DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_activity_user_time (user_id, created_at),
            INDEX idx_activity_time (created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    # 首次启用动态日志时，把已有业务表里的历史行为回填一遍，管理端不会一开始就是空表。
    # 只在日志表为空时执行，避免每次重启重复插入。
    try:
        if one("SELECT COUNT(*) AS c FROM `用户操作日志`")["c"] == 0:
            execute("""
                INSERT INTO `用户操作日志` (user_id, action, target, detail, path, method, created_at)
                SELECT id, '注册账号', username, '创建账号', '/api/auth/register', 'POST', created_at
                FROM `用户账号` WHERE created_at IS NOT NULL
            """)
            execute("""
                INSERT INTO `用户操作日志` (user_id, action, target, detail, path, method, created_at)
                SELECT user_id, '记录一餐', CONCAT(meal_type, ' · ', meal_date),
                       CONCAT(COALESCE(total_calories, 0), ' 千卡'), '/api/meals', 'POST', created_at
                FROM `三餐记录` WHERE created_at IS NOT NULL
            """)
            execute("""
                INSERT INTO `用户操作日志` (user_id, action, target, detail, path, method, created_at)
                SELECT user_id, '发布帖子', CONCAT('帖子 #', id), LEFT(COALESCE(content, ''), 80),
                       '/api/community/posts', 'POST', created_at
                FROM `社区帖子` WHERE created_at IS NOT NULL
            """)
            execute("""
                INSERT INTO `用户操作日志` (user_id, action, target, detail, path, method, created_at)
                SELECT user_id, '发表评论', CONCAT('帖子 #', post_id), LEFT(COALESCE(content, ''), 80),
                       '/api/community/comments', 'POST', created_at
                FROM `社区评论` WHERE created_at IS NOT NULL
            """)
            execute("""
                INSERT INTO `用户操作日志` (user_id, action, target, detail, path, method, created_at)
                SELECT user_id, '收藏菜品', dish_name, CONCAT(COALESCE(calories, 0), ' 千卡/100g'),
                       '/api/favorites', 'POST', created_at
                FROM `收藏菜品` WHERE created_at IS NOT NULL
            """)
            execute("""
                INSERT INTO `用户操作日志` (user_id, action, target, detail, path, method, created_at)
                SELECT user_id, '每日打卡', CAST(check_date AS CHAR), '完成当天打卡',
                       '/api/checkin', 'POST', created_at
                FROM `打卡记录` WHERE created_at IS NOT NULL
            """)
            execute("""
                INSERT INTO `用户操作日志` (user_id, action, target, detail, path, method, created_at)
                SELECT user_id, '拍照识别', COALESCE(corrected_name, predicted_name, '菜品'),
                       CONCAT('置信度 ', COALESCE(confidence, 0)), '/api/ai/recognize', 'POST', created_at
                FROM `识别历史` WHERE created_at IS NOT NULL
            """)
    except Exception:
        pass

    # 评论支持楼中楼
    添加字段("社区评论", "parent_id", "INT NULL")

    execute("""
        CREATE TABLE IF NOT EXISTS `社区通知` (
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
        CREATE TABLE IF NOT EXISTS `内容举报` (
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
        CREATE TABLE IF NOT EXISTS `识别历史` (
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
        CREATE TABLE IF NOT EXISTS `收藏菜品` (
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
        CREATE TABLE IF NOT EXISTS `饮食计划` (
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
        CREATE TABLE IF NOT EXISTS `通知订阅` (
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
        CREATE TABLE IF NOT EXISTS `通知日志` (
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
        CREATE TABLE IF NOT EXISTS `管理员审计` (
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
        CREATE TABLE IF NOT EXISTS `条码食品` (
            barcode VARCHAR(40) PRIMARY KEY,
            product_name VARCHAR(160) DEFAULT '',
            brand VARCHAR(120) DEFAULT '',
            nutrition_json TEXT,
            image_url VARCHAR(255) DEFAULT '',
            source VARCHAR(32) DEFAULT 'openfoodfacts',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
