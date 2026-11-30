import socket
HOST = "127.0.0.1"
PORT = 44444
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.connect((HOST, PORT))
msg = "Flume发送数据到Kafka测试消息\n"
s.send(msg.encode("utf-8"))
s.close()
print("消息发送完成")
