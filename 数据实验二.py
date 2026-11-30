import subprocess
import time

# ========= 这里改成你的kafka根目录 =========
KAFKA_HOME = r"C:\kafka_2.12-2.4.0\kafka_2.12-2.4.0"

if __name__ == "__main__":
    # 1. 启动ZooKeeper（在PyCharm后台进程运行）
    zk_cmd = [
        f"{KAFKA_HOME}\\bin\\windows\\zookeeper-server-start.bat",
        f"{KAFKA_HOME}\\config\\zookeeper.properties"
    ]
    print("==== 正在启动 Zookeeper ====")
    proc_zk = subprocess.Popen(zk_cmd)
    time.sleep(8)   # 等待ZK启动，不能太短

    # 2. 启动Kafka
    kafka_cmd = [
        f"{KAFKA_HOME}\\bin\\windows\\kafka-server-start.bat",
        f"{KAFKA_HOME}\\config\\server.properties"
    ]
    print("==== 正在启动 Kafka ====")
    proc_kafka = subprocess.Popen(kafka_cmd)
    time.sleep(5)

    print("\n✅ ZK + Kafka 全部启动完毕！现在可以运行生产者消费者代码了")
    print("⚠️  注意：不要关闭这个运行窗口，关闭就会停止kafka")

    # 等待进程保持运行
    proc_zk.wait()
    proc_kafka.wait()