from kafka import KafkaConsumer
import json

def recv_msg():
    consumer = KafkaConsumer(
        'mytopic',
        bootstrap_servers=['127.0.0.1:9092'],
        auto_offset_reset='earliest'
    )
    print("✅ 消费者已启动，正在等待消息...")
    for msg in consumer:
        data = json.loads(msg.value.decode("utf-8"))
        print("📩 收到消息：", data)

if __name__ == "__main__":
    recv_msg()