-- 问答记录表（第 32 张表）
-- 用途：用户在小程序「营养问答」里每问一句，就存一条，管理端能看到「谁问了什么、系统怎么答的」。
-- 执行：mysql -u root -p canteen < 数据库\增量_qa_logs.sql

SET FOREIGN_KEY_CHECKS = 0;

CREATE TABLE IF NOT EXISTS `问答记录` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int DEFAULT NULL COMMENT '提问用户，账号删了记录跟着删',
  `question` varchar(500) NOT NULL COMMENT '用户原话',
  `answer` text COMMENT '系统给出的回答全文',
  `source` varchar(20) DEFAULT '' COMMENT '回答来源：llm 本地模型 / rule 固定话术 / daily 日期天气',
  `intent` varchar(30) DEFAULT '' COMMENT '识别出来的意图',
  `provider` varchar(50) DEFAULT '' COMMENT '回答时用的模型名',
  `elapsed_ms` int DEFAULT 0 COMMENT '从收到请求到给出一共多少毫秒',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP COMMENT '提问时间',
  PRIMARY KEY (`id`),
  KEY `idx_qa_user_time` (`user_id`,`created_at`),
  KEY `idx_qa_time` (`created_at`),
  KEY `idx_qa_source` (`source`),
  CONSTRAINT `fk_qa_user` FOREIGN KEY (`user_id`) REFERENCES `用户账号` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

SET FOREIGN_KEY_CHECKS = 1;
