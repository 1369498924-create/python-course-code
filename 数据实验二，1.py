from kafka import KafkaProducer, KafkaConsumer
import json

# 生产者，发消息
def send_msg():
    producer = KafkaProducer(
        bootstrap_servers=['127.0.0.1:9092'],
        value_serializer=lambda x: json.dumps(x).encode('utf-8')
    )
    producer.send('mytopic', value={"msg": "hello kafka，pycharm直接跑"})
    producer.flush()
    print("消息发送成功")

# 消费者，收消息
def recv_msg():
    consumer = KafkaConsumer(
        'mytopic',
        bootstrap_servers=['127.0.0.1:9092'],
        auto_offset_reset='earliest',
        value_deserializer=lambda x: json.loads(x.decode('utf-8'))
    )
    for msg in consumer:
        print("收到消息：", msg.value)

if __name__ == "__main__":
    send_msg()
    #recv_msg()