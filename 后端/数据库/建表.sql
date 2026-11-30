-- 校园食堂营养助手 数据库建表脚本（MySQL 8）
-- 用法：在 Navicat 或 mysql 命令行里执行本文件即可重建全部表
CREATE DATABASE IF NOT EXISTS canteen DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE canteen;

DROP TABLE IF EXISTS `assessment_records`;
CREATE TABLE `assessment_records` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `assessment_key` varchar(30) NOT NULL,
  `score` int NOT NULL,
  `level` varchar(20) NOT NULL,
  `answers` text,
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_ar_user` (`user_id`,`assessment_key`,`created_at`),
  CONSTRAINT `fk_ar_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=9 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

DROP TABLE IF EXISTS `dishes`;
CREATE TABLE `dishes` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(60) NOT NULL,
  `category` varchar(20) NOT NULL,
  `canteen` varchar(30) DEFAULT '一食堂',
  `calories` int NOT NULL,
  `protein` decimal(5,1) DEFAULT '0.0',
  `carbs` decimal(5,1) DEFAULT '0.0',
  `fat` decimal(5,1) DEFAULT '0.0',
  `fiber` decimal(5,1) DEFAULT '0.0',
  `price` decimal(5,1) DEFAULT '0.0',
  `tags` text,
  `recommendation_score` decimal(5,1) DEFAULT '80.0',
  `vitamin_a` decimal(7,1) DEFAULT '0.0',
  `vitamin_c` decimal(7,1) DEFAULT '0.0',
  `calcium` decimal(7,1) DEFAULT '0.0',
  `iron` decimal(7,1) DEFAULT '0.0',
  `sodium` decimal(7,1) DEFAULT '0.0',
  `kind` varchar(20) DEFAULT NULL COMMENT '种类',
  `nutri_tags` varchar(200) DEFAULT NULL COMMENT '关键营养素',
  `allergens` varchar(200) DEFAULT '[]' COMMENT '过敏原：花生/海鲜/麸质/蛋/奶/大豆/坚果/芝麻/芒果/酒精（JSON）',
  `special_tags` varchar(200) DEFAULT '[]' COMMENT '特殊人群：清真/素食/低糖/低脂/低钠/高纤维/痛风友好/术后清淡/软食（JSON）',
  `cholesterol` decimal(7,1) DEFAULT '0.0' COMMENT '胆固醇 mg',
  `potassium` decimal(7,1) DEFAULT '0.0' COMMENT '钾 mg',
  `magnesium` decimal(7,1) DEFAULT '0.0' COMMENT '镁 mg',
  `zinc` decimal(7,1) DEFAULT '0.0' COMMENT '锌 mg',
  `phosphorus` decimal(7,1) DEFAULT '0.0' COMMENT '磷 mg',
  `pinyin` varchar(120) DEFAULT '' COMMENT '菜名全拼，搜索用',
  `pinyin_initials` varchar(60) DEFAULT '' COMMENT '菜名首字母，搜索用',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=137 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

DROP TABLE IF EXISTS `exercise_logs`;
CREATE TABLE `exercise_logs` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `exercise_type` varchar(20) NOT NULL,
  `duration_min` int DEFAULT '0',
  `distance_km` decimal(5,1) DEFAULT '0.0',
  `load_kg` decimal(5,1) DEFAULT '0.0',
  `reps` int DEFAULT '0',
  `sets` int DEFAULT '0',
  `calories` int DEFAULT '0',
  `log_date` date NOT NULL,
  `note` varchar(100) DEFAULT '',
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_ex_log` (`user_id`,`log_date`),
  CONSTRAINT `fk_ex_log_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=12 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

DROP TABLE IF EXISTS `exercise_settings`;
CREATE TABLE `exercise_settings` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `run_pace` decimal(4,1) DEFAULT '6.0',
  `deadlift_weight` decimal(5,1) DEFAULT '60.0',
  `deadlift_reps` int DEFAULT '5',
  `deadlift_sets` int DEFAULT '5',
  `dumbbell_weight` decimal(4,1) DEFAULT '8.0',
  `dumbbell_reps` int DEFAULT '12',
  `dumbbell_sets` int DEFAULT '4',
  `updated_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `jump_rope_rpm` int DEFAULT '110',
  `fast_walk_speed` decimal(4,1) DEFAULT '6.0',
  `walk_speed` decimal(4,1) DEFAULT '4.0',
  `stairs_floors_per_min` decimal(4,1) DEFAULT '3.0',
  `pushup_rpm` int DEFAULT '20',
  `situp_rpm` int DEFAULT '20',
  `pullup_rpm` int DEFAULT '8',
  `frog_jump_rpm` int DEFAULT '20',
  PRIMARY KEY (`id`),
  UNIQUE KEY `user_id` (`user_id`),
  CONSTRAINT `fk_ex_set_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

DROP TABLE IF EXISTS `meal_items`;
CREATE TABLE `meal_items` (
  `id` int NOT NULL AUTO_INCREMENT,
  `meal_record_id` int NOT NULL,
  `dish_name` varchar(60) NOT NULL,
  `portion` decimal(4,1) DEFAULT '1.0',
  `calories` int DEFAULT '0',
  `protein` decimal(5,1) DEFAULT '0.0',
  `carbs` decimal(5,1) DEFAULT '0.0',
  `fat` decimal(5,1) DEFAULT '0.0',
  `fiber` decimal(6,1) DEFAULT '0.0',
  `vitamin_a` decimal(7,1) DEFAULT '0.0',
  `vitamin_c` decimal(7,1) DEFAULT '0.0',
  `calcium` decimal(7,1) DEFAULT '0.0',
  `iron` decimal(7,1) DEFAULT '0.0',
  `sodium` decimal(7,1) DEFAULT '0.0',
  PRIMARY KEY (`id`),
  KEY `idx_record` (`meal_record_id`),
  CONSTRAINT `fk_item_record` FOREIGN KEY (`meal_record_id`) REFERENCES `meal_records` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=15 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

DROP TABLE IF EXISTS `meal_records`;
CREATE TABLE `meal_records` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `meal_type` varchar(20) NOT NULL,
  `meal_date` date NOT NULL,
  `total_calories` int DEFAULT '0',
  `total_protein` decimal(6,1) DEFAULT '0.0',
  `total_carbs` decimal(6,1) DEFAULT '0.0',
  `total_fat` decimal(6,1) DEFAULT '0.0',
  `note` varchar(255) DEFAULT '',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `total_fiber` decimal(6,1) DEFAULT '0.0',
  `total_vitamin_a` decimal(7,1) DEFAULT '0.0',
  `total_vitamin_c` decimal(7,1) DEFAULT '0.0',
  `total_calcium` decimal(7,1) DEFAULT '0.0',
  `total_iron` decimal(7,1) DEFAULT '0.0',
  `total_sodium` decimal(7,1) DEFAULT '0.0',
  PRIMARY KEY (`id`),
  KEY `idx_user_date` (`user_id`,`meal_date`),
  CONSTRAINT `fk_meal_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=9 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

DROP TABLE IF EXISTS `user_profiles`;
CREATE TABLE `user_profiles` (
  `user_id` int NOT NULL,
  `height` decimal(5,1) DEFAULT NULL,
  `weight` decimal(5,1) DEFAULT NULL,
  `age` int DEFAULT NULL,
  `gender` varchar(10) DEFAULT 'male',
  `activity_level` varchar(20) DEFAULT 'light',
  `goal` varchar(20) DEFAULT 'maintain',
  `dietary_preferences` text,
  `allergies` text,
  `diet_style` text,
  `conditions` text,
  `special_groups` text,
  `body_shape` varchar(20) DEFAULT '',
  `target_shape` varchar(20) DEFAULT '',
  `meal_budget` decimal(10,2) DEFAULT 0,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`user_id`),
  CONSTRAINT `fk_profile_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

DROP TABLE IF EXISTS `users`;
CREATE TABLE `users` (
  `id` int NOT NULL AUTO_INCREMENT,
  `username` varchar(50) NOT NULL,
  `password` varchar(120) NOT NULL,
  `nickname` varchar(50) DEFAULT '',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `username` (`username`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
