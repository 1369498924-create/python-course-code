-- 校园食堂营养助手 完整建表脚本（32 张表，中文表名 + 中文字段注释）
-- 由现有数据库直接导出，结构与线上完全一致
-- 用法：mysql -u root -p < 完整建表_中文表名_含注释.sql
-- 说明：字段名保留英文（接口 JSON 的 key 依赖英文key），注释为中文

CREATE DATABASE IF NOT EXISTS canteen DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE canteen;
SET FOREIGN_KEY_CHECKS = 0;


/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;
DROP TABLE IF EXISTS `三餐记录`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `三餐记录` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `meal_type` varchar(20) NOT NULL COMMENT '餐次',
  `meal_date` date NOT NULL COMMENT '用餐日期',
  `total_calories` int DEFAULT '0' COMMENT '总热量(千卡)',
  `total_protein` decimal(6,1) DEFAULT '0.0' COMMENT '总蛋白质(克)',
  `total_carbs` decimal(6,1) DEFAULT '0.0' COMMENT '总碳水(克)',
  `total_fat` decimal(6,1) DEFAULT '0.0' COMMENT '总脂肪(克)',
  `note` varchar(255) DEFAULT '' COMMENT '备注',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `total_fiber` decimal(6,1) DEFAULT '0.0' COMMENT '总膳食纤维(克)',
  `total_vitamin_a` decimal(7,1) DEFAULT '0.0' COMMENT '总维生素A(微克)',
  `total_vitamin_c` decimal(7,1) DEFAULT '0.0' COMMENT '总维生素C(毫克)',
  `total_calcium` decimal(7,1) DEFAULT '0.0' COMMENT '总钙(毫克)',
  `total_iron` decimal(7,1) DEFAULT '0.0' COMMENT '总铁(毫克)',
  `total_sodium` decimal(7,1) DEFAULT '0.0' COMMENT '总钠(毫克)',
  `total_price` decimal(10,2) DEFAULT '0.00' COMMENT '总价(元)',
  PRIMARY KEY (`id`),
  KEY `idx_user_date` (`user_id`,`meal_date`),
  CONSTRAINT `fk_meal_user` FOREIGN KEY (`user_id`) REFERENCES `用户账号` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=56 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='每餐的汇总记录';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `主页访客`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `主页访客` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `profile_user_id` int NOT NULL COMMENT '主页所属用户ID',
  `viewer_id` int NOT NULL COMMENT '访客用户ID',
  `visit_count` int DEFAULT '1' COMMENT '访问次数',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `last_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '最近访问时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_profile_viewer` (`profile_user_id`,`viewer_id`),
  KEY `idx_profile_owner` (`profile_user_id`),
  KEY `idx_profile_last` (`last_at`)
) ENGINE=InnoDB AUTO_INCREMENT=20 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='主页访客记录';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `健康档案`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `健康档案` (
  `user_id` int NOT NULL COMMENT '用户ID',
  `height` decimal(5,1) DEFAULT NULL COMMENT '身高(厘米)',
  `weight` decimal(5,1) DEFAULT NULL COMMENT '体重(公斤)',
  `age` int DEFAULT NULL COMMENT '年龄',
  `gender` varchar(10) DEFAULT 'male' COMMENT '性别',
  `activity_level` varchar(20) DEFAULT 'light' COMMENT '活动强度',
  `goal` varchar(20) DEFAULT 'maintain' COMMENT '健康目标',
  `dietary_preferences` text COMMENT '饮食偏好',
  `allergies` text COMMENT '过敏原',
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `diet_style` text COMMENT '饮食方式',
  `conditions` text COMMENT '疾病情况',
  `body_shape` varchar(20) DEFAULT '' COMMENT '当前体型',
  `target_shape` varchar(20) DEFAULT '' COMMENT '目标体型',
  `meal_budget` decimal(10,2) DEFAULT '0.00' COMMENT '每日餐费预算(元)',
  `special_groups` text COMMENT '特殊人群',
  `meal_budget_breakfast` decimal(10,2) DEFAULT '0.00' COMMENT '早餐预算(元)',
  `meal_budget_lunch` decimal(10,2) DEFAULT '0.00' COMMENT '午餐预算(元)',
  `meal_budget_dinner` decimal(10,2) DEFAULT '0.00' COMMENT '晚餐预算(元)',
  PRIMARY KEY (`user_id`),
  CONSTRAINT `fk_profile_user` FOREIGN KEY (`user_id`) REFERENCES `用户账号` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='身高体重年龄、目标、疾病与预算等健康信息';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `健康评测`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `健康评测` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `assessment_key` varchar(30) NOT NULL COMMENT '评测项目标识',
  `score` int NOT NULL COMMENT '得分',
  `level` varchar(20) NOT NULL COMMENT '等级',
  `answers` text COMMENT '作答内容',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_ar_user` (`user_id`,`assessment_key`,`created_at`),
  CONSTRAINT `fk_ar_user` FOREIGN KEY (`user_id`) REFERENCES `用户账号` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=21 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='健康自评问卷结果';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `内容举报`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `内容举报` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `reporter_id` int NOT NULL COMMENT '举报人ID',
  `target_type` varchar(16) NOT NULL DEFAULT 'post' COMMENT '举报对象类型',
  `target_id` int NOT NULL COMMENT '举报对象ID',
  `reason` varchar(300) DEFAULT '' COMMENT '原因',
  `status` varchar(16) NOT NULL DEFAULT 'pending' COMMENT '处理状态',
  `handled_by` int DEFAULT NULL COMMENT '处理人ID',
  `handled_at` datetime DEFAULT NULL COMMENT '处理时间',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_report_status` (`status`,`created_at`),
  KEY `idx_report_target` (`target_type`,`target_id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='违规内容举报';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `打卡记录`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `打卡记录` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `check_date` date NOT NULL COMMENT '打卡日期',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_check` (`user_id`,`check_date`)
) ENGINE=InnoDB AUTO_INCREMENT=30 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='每日打卡';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `收藏菜品`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `收藏菜品` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `dish_name` varchar(100) NOT NULL COMMENT '菜名',
  `calories` int DEFAULT '0' COMMENT '热量(千卡)',
  `protein` decimal(10,1) DEFAULT '0.0' COMMENT '蛋白质(克)',
  `carbs` decimal(10,1) DEFAULT '0.0' COMMENT '碳水化合物(克)',
  `fat` decimal(10,1) DEFAULT '0.0' COMMENT '脂肪(克)',
  `fiber` decimal(10,1) DEFAULT '0.0' COMMENT '膳食纤维(克)',
  `sodium` decimal(10,1) DEFAULT '0.0' COMMENT '钠(毫克)',
  `price` decimal(10,1) DEFAULT '0.0' COMMENT '价格(元)',
  `source` varchar(24) DEFAULT 'manual' COMMENT '收藏来源',
  `use_count` int DEFAULT '0' COMMENT '使用次数',
  `last_used_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '最近使用时间',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_favorite_user_dish` (`user_id`,`dish_name`),
  KEY `idx_favorite_user` (`user_id`,`last_used_at`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户收藏与常用菜';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `条码食品`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `条码食品` (
  `barcode` varchar(40) NOT NULL COMMENT '条形码',
  `product_name` varchar(160) DEFAULT '' COMMENT '商品名称',
  `brand` varchar(120) DEFAULT '' COMMENT '品牌',
  `nutrition_json` text COMMENT '营养数据JSON',
  `image_url` varchar(255) DEFAULT '' COMMENT '图片地址',
  `source` varchar(32) DEFAULT 'openfoodfacts' COMMENT '数据来源',
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`barcode`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='扫码查到的包装食品';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `榜单历史`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `榜单历史` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `rank_date` date NOT NULL COMMENT '榜单日期',
  `metric` varchar(20) DEFAULT 'heat' COMMENT '排行指标',
  `items` longtext NOT NULL COMMENT '榜单条目',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_rank_date` (`rank_date`)
) ENGINE=InnoDB AUTO_INCREMENT=27 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='每日榜单快照';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `用户勋章`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `用户勋章` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `badge_key` varchar(32) NOT NULL COMMENT '勋章标识',
  `earned_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '获得时间',
  `notified` tinyint DEFAULT '0' COMMENT '是否已提醒',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_badge` (`user_id`,`badge_key`)
) ENGINE=InnoDB AUTO_INCREMENT=4146 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户获得的勋章与佩戴状态';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `用户操作日志`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `用户操作日志` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `action` varchar(64) NOT NULL COMMENT '操作动作',
  `target` varchar(160) DEFAULT '' COMMENT '操作对象',
  `detail` varchar(400) DEFAULT '' COMMENT '详情',
  `path` varchar(160) DEFAULT '' COMMENT '请求路径',
  `method` varchar(8) DEFAULT '' COMMENT '请求方法',
  `ip` varchar(64) DEFAULT '' COMMENT '客户端IP',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_activity_user_time` (`user_id`,`created_at`),
  KEY `idx_activity_time` (`created_at`)
) ENGINE=InnoDB AUTO_INCREMENT=3046 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户行为留痕';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `用户账号`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `用户账号` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `username` varchar(50) NOT NULL COMMENT '用户名',
  `password` varchar(120) NOT NULL COMMENT '密码(哈希)',
  `nickname` varchar(50) DEFAULT '' COMMENT '昵称',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `avatar_url` varchar(255) DEFAULT '' COMMENT '头像地址',
  `worn_badge` varchar(32) DEFAULT NULL COMMENT '佩戴中的勋章',
  `profile_incognito` tinyint DEFAULT '0' COMMENT '隐身访问',
  `show_likes` tinyint DEFAULT '1' COMMENT '公开点赞记录',
  `show_following` tinyint DEFAULT '1' COMMENT '公开关注列表',
  `show_followers` tinyint DEFAULT '1' COMMENT '公开粉丝列表',
  `allow_profile_view` tinyint DEFAULT '1' COMMENT '允许查看主页',
  `home_theme` varchar(24) DEFAULT 'forest' COMMENT '首页主题',
  `home_theme_image` varchar(255) DEFAULT '' COMMENT '首页主题背景图',
  `show_username` tinyint DEFAULT '1' COMMENT '公开用户名',
  `allow_follow` tinyint DEFAULT '1' COMMENT '允许被关注',
  `wechat_openid` varchar(64) DEFAULT NULL COMMENT '微信OpenID',
  `wechat_unionid` varchar(64) DEFAULT NULL COMMENT '微信UnionID',
  `password_reset_code` varchar(255) DEFAULT NULL COMMENT '找回密码验证码',
  `password_reset_expires` datetime DEFAULT NULL COMMENT '验证码过期时间',
  `password_reset_attempts` int DEFAULT '0' COMMENT '验证码尝试次数',
  `last_login_at` datetime DEFAULT NULL COMMENT '最后登录时间',
  `account_status` varchar(16) DEFAULT 'active' COMMENT '账号状态',
  `profile_wallpaper` varchar(255) DEFAULT '' COMMENT '主页壁纸',
  `last_seen_at` datetime DEFAULT NULL COMMENT '最后活跃时间',
  `mute_until` datetime DEFAULT NULL COMMENT '禁言到期时间',
  `mute_reason` varchar(200) DEFAULT '' COMMENT '禁言原因',
  `dm_ban` tinyint DEFAULT '0' COMMENT '是否私信封禁',
  `dm_ban_until` datetime DEFAULT NULL COMMENT '私信封禁到期时间',
  `dm_ban_reason` varchar(200) DEFAULT '' COMMENT '私信封禁原因',
  `status_reason` varchar(200) DEFAULT '' COMMENT '状态原因',
  PRIMARY KEY (`id`),
  UNIQUE KEY `username` (`username`),
  UNIQUE KEY `uk_users_wechat_openid` (`wechat_openid`)
) ENGINE=InnoDB AUTO_INCREMENT=35 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='账号主体：登录、资料、状态与隐私开关';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `社区关注`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `社区关注` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `follower_id` int NOT NULL COMMENT '关注人ID',
  `following_id` int NOT NULL COMMENT '被关注人ID',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `remark` varchar(50) DEFAULT '' COMMENT '备注名',
  `read_at` datetime DEFAULT NULL COMMENT '已读时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_follow` (`follower_id`,`following_id`),
  KEY `idx_following` (`following_id`)
) ENGINE=InnoDB AUTO_INCREMENT=19 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='关注关系';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `社区分享`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `社区分享` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `post_id` int NOT NULL COMMENT '帖子ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_post_sharer` (`post_id`,`user_id`),
  KEY `idx_share_post` (`post_id`)
) ENGINE=InnoDB AUTO_INCREMENT=18 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='分享明细';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `社区帖子`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `社区帖子` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `content` varchar(500) NOT NULL COMMENT '帖子正文',
  `meal_type` varchar(20) DEFAULT '' COMMENT '餐次',
  `dish_name` varchar(100) DEFAULT '' COMMENT '菜名',
  `image_url` varchar(255) DEFAULT '' COMMENT '图片地址',
  `calories` int DEFAULT '0' COMMENT '热量(千卡)',
  `like_count` int DEFAULT '0' COMMENT '点赞数',
  `comment_count` int DEFAULT '0' COMMENT '评论数',
  `share_count` int DEFAULT '0' COMMENT '分享数',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `view_count` int DEFAULT '0' COMMENT '浏览数',
  PRIMARY KEY (`id`),
  KEY `idx_post_like` (`like_count`),
  KEY `idx_post_user` (`user_id`),
  KEY `idx_post_time` (`created_at`)
) ENGINE=InnoDB AUTO_INCREMENT=29 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='社区发布的饮食动态';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `社区浏览`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `社区浏览` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `post_id` int NOT NULL COMMENT '帖子ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_post_viewer` (`post_id`,`user_id`),
  KEY `idx_view_post` (`post_id`)
) ENGINE=InnoDB AUTO_INCREMENT=304 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='浏览去重记录';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `社区点赞`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `社区点赞` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `post_id` int NOT NULL COMMENT '帖子ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_post_user` (`post_id`,`user_id`),
  KEY `idx_like_user` (`user_id`)
) ENGINE=InnoDB AUTO_INCREMENT=13 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='点赞明细';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `社区评论`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `社区评论` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `post_id` int NOT NULL COMMENT '帖子ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `content` varchar(255) NOT NULL COMMENT '评论内容',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `parent_id` int DEFAULT NULL COMMENT '父级ID',
  `image_url` varchar(255) DEFAULT '' COMMENT '图片地址',
  PRIMARY KEY (`id`),
  KEY `idx_comment_post` (`post_id`)
) ENGINE=InnoDB AUTO_INCREMENT=14 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='帖子评论';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `社区通知`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `社区通知` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `type` varchar(24) NOT NULL COMMENT '通知类型',
  `actor_id` int DEFAULT NULL COMMENT '触发人ID',
  `post_id` int DEFAULT NULL COMMENT '帖子ID',
  `comment_id` int DEFAULT NULL COMMENT '评论ID',
  `content` varchar(500) DEFAULT '' COMMENT '内容',
  `is_read` tinyint DEFAULT '0' COMMENT '是否已读',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_notice_user` (`user_id`,`is_read`,`created_at`),
  KEY `idx_notice_post` (`post_id`)
) ENGINE=InnoDB AUTO_INCREMENT=8 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='互动通知';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `私信消息`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `私信消息` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `sender_id` int NOT NULL COMMENT '发送人ID',
  `receiver_id` int NOT NULL COMMENT '接收人ID',
  `content` varchar(500) NOT NULL COMMENT '消息内容',
  `is_read` tinyint(1) NOT NULL DEFAULT '0' COMMENT '是否已读',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `msg_type` varchar(20) NOT NULL DEFAULT 'text' COMMENT '消息类型',
  PRIMARY KEY (`id`),
  KEY `idx_sender` (`sender_id`),
  KEY `idx_receiver` (`receiver_id`,`is_read`)
) ENGINE=InnoDB AUTO_INCREMENT=74 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='一对一私信';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `管理员审计`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `管理员审计` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `action` varchar(48) NOT NULL COMMENT '操作动作',
  `target` varchar(120) DEFAULT '' COMMENT '操作对象',
  `detail` varchar(500) DEFAULT '' COMMENT '详情',
  `operator` varchar(64) DEFAULT 'admin' COMMENT '操作人',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_audit_time` (`created_at`)
) ENGINE=InnoDB AUTO_INCREMENT=65 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='管理端操作审计';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `菜品`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `菜品` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `name` varchar(60) NOT NULL COMMENT '菜名',
  `category` varchar(20) NOT NULL COMMENT '分类',
  `canteen` varchar(30) DEFAULT '一食堂' COMMENT '食堂',
  `calories` int NOT NULL COMMENT '热量(千卡/份)',
  `protein` decimal(5,1) DEFAULT '0.0' COMMENT '蛋白质(克)',
  `carbs` decimal(5,1) DEFAULT '0.0' COMMENT '碳水化合物(克)',
  `fat` decimal(5,1) DEFAULT '0.0' COMMENT '脂肪(克)',
  `fiber` decimal(5,1) DEFAULT '0.0' COMMENT '膳食纤维(克)',
  `price` decimal(5,1) DEFAULT '0.0' COMMENT '价格(元/份)',
  `tags` text COMMENT '标签',
  `recommendation_score` decimal(5,1) DEFAULT '80.0' COMMENT '推荐分',
  `vitamin_a` decimal(7,1) DEFAULT '0.0' COMMENT '维生素A(微克)',
  `vitamin_c` decimal(7,1) DEFAULT '0.0' COMMENT '维生素C(毫克)',
  `calcium` decimal(7,1) DEFAULT '0.0' COMMENT '钙(毫克)',
  `iron` decimal(7,1) DEFAULT '0.0' COMMENT '铁(毫克)',
  `sodium` decimal(7,1) DEFAULT '0.0' COMMENT '钠(毫克)',
  `kind` varchar(20) DEFAULT NULL COMMENT '种类',
  `nutri_tags` varchar(200) DEFAULT NULL COMMENT '营养标签',
  `allergens` varchar(200) DEFAULT '[]' COMMENT '过敏原',
  `special_tags` varchar(200) DEFAULT '[]' COMMENT '特殊标签',
  `cholesterol` decimal(7,1) DEFAULT '0.0' COMMENT '胆固醇(毫克)',
  `potassium` decimal(7,1) DEFAULT '0.0' COMMENT '钾(毫克)',
  `magnesium` decimal(7,1) DEFAULT '0.0' COMMENT '镁(毫克)',
  `zinc` decimal(7,1) DEFAULT '0.0' COMMENT '锌(毫克)',
  `phosphorus` decimal(7,1) DEFAULT '0.0' COMMENT '磷(毫克)',
  `pinyin` varchar(120) DEFAULT '' COMMENT '名称拼音',
  `pinyin_initials` varchar(60) DEFAULT '' COMMENT '名称拼音首字母',
  `image_url` varchar(255) NOT NULL DEFAULT '' COMMENT '图片地址',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=880 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='食堂菜品库：菜名、分类、营养、价格与图片';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `菜品提交`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `菜品提交` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `name` varchar(60) NOT NULL COMMENT '菜名',
  `category` varchar(20) NOT NULL DEFAULT '荤菜' COMMENT '分类',
  `kind` varchar(20) DEFAULT '' COMMENT '种类',
  `canteen` varchar(30) NOT NULL DEFAULT '一食堂' COMMENT '食堂',
  `calories` decimal(8,1) NOT NULL DEFAULT '0.0' COMMENT '热量(千卡)',
  `protein` decimal(6,1) NOT NULL DEFAULT '0.0' COMMENT '蛋白质(克)',
  `carbs` decimal(6,1) NOT NULL DEFAULT '0.0' COMMENT '碳水化合物(克)',
  `fat` decimal(6,1) NOT NULL DEFAULT '0.0' COMMENT '脂肪(克)',
  `fiber` decimal(6,1) NOT NULL DEFAULT '0.0' COMMENT '膳食纤维(克)',
  `sodium` decimal(8,1) NOT NULL DEFAULT '0.0' COMMENT '钠(毫克)',
  `price` decimal(6,1) NOT NULL DEFAULT '0.0' COMMENT '价格(元)',
  `tags` varchar(200) DEFAULT '[]' COMMENT '标签',
  `allergens` varchar(200) DEFAULT '[]' COMMENT '过敏原',
  `special_tags` varchar(200) DEFAULT '[]' COMMENT '特殊标签',
  `note` varchar(500) DEFAULT '' COMMENT '提交说明',
  `status` varchar(20) NOT NULL DEFAULT 'pending' COMMENT '审核状态',
  `reject_reason` varchar(300) DEFAULT '' COMMENT '驳回原因',
  `approved_dish_id` int DEFAULT NULL COMMENT '通过后生成的菜品ID',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `reviewed_at` datetime DEFAULT NULL COMMENT '审核时间',
  `image_url` varchar(255) DEFAULT '' COMMENT '图片地址',
  `vitamin_a` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '维生素A(微克)',
  `vitamin_c` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '维生素C(毫克)',
  `calcium` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '钙(毫克)',
  `iron` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '铁(毫克)',
  `cholesterol` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '胆固醇(毫克)',
  `potassium` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '钾(毫克)',
  `magnesium` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '镁(毫克)',
  `zinc` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '锌(毫克)',
  `phosphorus` decimal(7,1) NOT NULL DEFAULT '0.0' COMMENT '磷(毫克)',
  PRIMARY KEY (`id`),
  KEY `idx_dish_submissions_status` (`status`),
  KEY `idx_dish_submissions_user` (`user_id`)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户提交的待审核菜品';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `营养补偿计划`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `营养补偿计划` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `plan_date` date NOT NULL COMMENT '计划日期',
  `source_date` date NOT NULL COMMENT '来源日期',
  `accepted` tinyint DEFAULT '0' COMMENT '是否接受',
  `score` int DEFAULT '0' COMMENT '得分',
  `items` text COMMENT '补偿条目',
  `message` varchar(255) DEFAULT '' COMMENT '提示语',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_plan` (`user_id`,`plan_date`)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='昨日营养结余的补偿方案';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `识别历史`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `识别历史` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `image_url` varchar(255) DEFAULT '' COMMENT '图片地址',
  `predicted_name` varchar(100) DEFAULT '' COMMENT '模型识别菜名',
  `corrected_name` varchar(100) DEFAULT '' COMMENT '用户纠正菜名',
  `confidence` decimal(8,2) DEFAULT '0.00' COMMENT '置信度',
  `nutrition_json` text COMMENT '营养数据JSON',
  `meal_record_id` int DEFAULT NULL COMMENT '三餐记录ID',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_recognition_user` (`user_id`,`created_at`)
) ENGINE=InnoDB AUTO_INCREMENT=79 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='拍照识别的历史与纠错';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `运动记录`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `运动记录` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `exercise_type` varchar(20) NOT NULL COMMENT '运动类型',
  `duration_min` int DEFAULT '0' COMMENT '时长(分钟)',
  `distance_km` decimal(5,1) DEFAULT '0.0' COMMENT '距离(公里)',
  `load_kg` decimal(5,1) DEFAULT '0.0' COMMENT '负重(公斤)',
  `reps` int DEFAULT '0' COMMENT '次数',
  `sets` int DEFAULT '0' COMMENT '组数',
  `calories` int DEFAULT '0' COMMENT '热量(千卡)',
  `log_date` date NOT NULL COMMENT '记录日期',
  `note` varchar(100) DEFAULT '' COMMENT '备注',
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_ex_log` (`user_id`,`log_date`),
  CONSTRAINT `fk_ex_log_user` FOREIGN KEY (`user_id`) REFERENCES `用户账号` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=21 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='运动消耗记录';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `运动设置`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `运动设置` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `run_pace` decimal(4,1) DEFAULT '6.0' COMMENT '跑步配速(分/公里)',
  `deadlift_weight` decimal(5,1) DEFAULT '60.0' COMMENT '硬拉重量(公斤)',
  `deadlift_reps` int DEFAULT '5' COMMENT '硬拉次数',
  `deadlift_sets` int DEFAULT '5' COMMENT '硬拉组数',
  `dumbbell_weight` decimal(4,1) DEFAULT '8.0' COMMENT '哑铃重量(公斤)',
  `dumbbell_reps` int DEFAULT '12' COMMENT '哑铃次数',
  `dumbbell_sets` int DEFAULT '4' COMMENT '哑铃组数',
  `updated_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `jump_rope_rpm` int DEFAULT '110' COMMENT '跳绳频率(次/分)',
  `fast_walk_speed` decimal(4,1) DEFAULT '6.0' COMMENT '快走速度(公里/时)',
  `walk_speed` decimal(4,1) DEFAULT '4.0' COMMENT '步行速度(公里/时)',
  `stairs_floors_per_min` decimal(4,1) DEFAULT '3.0' COMMENT '爬楼速度(层/分)',
  `pushup_rpm` int DEFAULT '20' COMMENT '俯卧撑频率(次/分)',
  `situp_rpm` int DEFAULT '20' COMMENT '仰卧起坐频率(次/分)',
  `pullup_rpm` int DEFAULT '8' COMMENT '引体向上频率(次/分)',
  `frog_jump_rpm` int DEFAULT '20' COMMENT '蛙跳频率(次/分)',
  PRIMARY KEY (`id`),
  UNIQUE KEY `user_id` (`user_id`),
  CONSTRAINT `fk_ex_set_user` FOREIGN KEY (`user_id`) REFERENCES `用户账号` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='各运动的个人参数';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `通知日志`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `通知日志` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `template_id` varchar(80) DEFAULT '' COMMENT '消息模板ID',
  `scene` varchar(24) DEFAULT '' COMMENT '使用场景',
  `status` varchar(16) DEFAULT 'pending' COMMENT '发送状态',
  `error` varchar(500) DEFAULT '' COMMENT '错误信息',
  `payload_json` text COMMENT '消息载荷JSON',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_notice_log_user` (`user_id`,`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='订阅消息发送记录';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `通知订阅`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `通知订阅` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `template_id` varchar(80) NOT NULL COMMENT '消息模板ID',
  `scene` varchar(24) NOT NULL DEFAULT 'general' COMMENT '使用场景',
  `accepted` tinyint DEFAULT '0' COMMENT '是否接受',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `expires_at` datetime DEFAULT NULL COMMENT '过期时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_notice_sub` (`user_id`,`template_id`,`scene`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='订阅消息授权';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `问答记录`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `问答记录` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int DEFAULT NULL COMMENT '用户ID',
  `question` varchar(500) NOT NULL COMMENT '提问内容',
  `answer` text COMMENT '回答内容',
  `source` varchar(20) DEFAULT '' COMMENT '来源',
  `intent` varchar(30) DEFAULT '' COMMENT '意图',
  `provider` varchar(50) DEFAULT '' COMMENT '回答来源',
  `elapsed_ms` int DEFAULT '0' COMMENT '耗时(毫秒)',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_qa_user_time` (`user_id`,`created_at`),
  KEY `idx_qa_time` (`created_at`),
  KEY `idx_qa_source` (`source`),
  CONSTRAINT `fk_qa_user` FOREIGN KEY (`user_id`) REFERENCES `用户账号` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='营养问答的提问与回答';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `餐次明细`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `餐次明细` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `meal_record_id` int NOT NULL COMMENT '三餐记录ID',
  `dish_name` varchar(60) NOT NULL COMMENT '菜名',
  `portion` decimal(4,1) DEFAULT '1.0' COMMENT '份量',
  `calories` int DEFAULT '0' COMMENT '热量(千卡)',
  `protein` decimal(5,1) DEFAULT '0.0' COMMENT '蛋白质(克)',
  `carbs` decimal(5,1) DEFAULT '0.0' COMMENT '碳水化合物(克)',
  `fat` decimal(5,1) DEFAULT '0.0' COMMENT '脂肪(克)',
  `fiber` decimal(6,1) DEFAULT '0.0' COMMENT '膳食纤维(克)',
  `vitamin_a` decimal(7,1) DEFAULT '0.0' COMMENT '维生素A(微克)',
  `vitamin_c` decimal(7,1) DEFAULT '0.0' COMMENT '维生素C(毫克)',
  `calcium` decimal(7,1) DEFAULT '0.0' COMMENT '钙(毫克)',
  `iron` decimal(7,1) DEFAULT '0.0' COMMENT '铁(毫克)',
  `sodium` decimal(7,1) DEFAULT '0.0' COMMENT '钠(毫克)',
  PRIMARY KEY (`id`),
  KEY `idx_record` (`meal_record_id`),
  CONSTRAINT `fk_item_record` FOREIGN KEY (`meal_record_id`) REFERENCES `三餐记录` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=60 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='一餐里逐道菜的明细';
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `饮食计划`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `饮食计划` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '用户ID',
  `plan_date` date NOT NULL COMMENT '计划日期',
  `meal_type` varchar(16) NOT NULL COMMENT '餐次',
  `items_json` text COMMENT '条目JSON',
  `total_calories` int DEFAULT '0' COMMENT '总热量(千卡)',
  `total_price` decimal(10,1) DEFAULT '0.0' COMMENT '总价(元)',
  `status` varchar(16) DEFAULT 'suggested' COMMENT '计划状态',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_diet_plan_user_date_meal` (`user_id`,`plan_date`,`meal_type`),
  KEY `idx_diet_plan_user_date` (`user_id`,`plan_date`)
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='按天生成的饮食计划';
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;


SET FOREIGN_KEY_CHECKS = 1;
