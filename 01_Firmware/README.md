> 旧稿，仅存档。双片接线、测试和 Arduino IDE 操作统一按根目录 00_开始.html。

# Arduino IDE 操作卡

一次只打开一个同名文件夹的 .ino，HallDisplay.h 必须留在同目录。不要把三个程序放进一个草图。现有主板能跑霍尔时无需先重刷。换程序前有原固件备份，关闭所有占用端口的软件、停止 Web 服务并断开电极和肌电板。

|程序|第 4 列 G4|第 5 列 G5|第 6 列 G6|
|---|---|---|---|
|NeuroGripS3_OTG / 已用基线|霍尔|−1|−1|
|NG1_FSR / 新增，接好压力片分压后用|霍尔|压力片 ADC|−1|
|NG1_G6_Bench / 新增，纯电阻台架|霍尔|−1|假信号 ADC|

1. Arduino IDE 安装 esp32 by Espressif Systems。这里复现用 4.0.0，Wire 已内置。Board 选 ESP32S3 Dev Module，USB Mode 选 Hardware CDC and JTAG，USB CDC On Boot 选 Enabled，Upload Mode 选 UART0 / Hardware CDC，Upload Speed 115200，关闭整片擦除。Flash 和 PSRAM 不凭图片猜，保留已验证配置。
2. 数据线接板背 **OTG**。端口列表选插拔后新增端口，COM6 仅是过去的例子。识别失败时按住 BOOT，点按 RST，松开 BOOT，重新选端口。确保服务已停止、无其他串口工具。
3. 先点验证，成功再上传。结束如未运行点按 RST，必要时重选新枚举端口。首秒松开球，串口监视器 115200，正常每行六列。OLED 显示 HALL 和相对开机前 50 个样本均值的差 D，换 FSR 程序也保持此显示。数字变化不等于接线正确，请独立按压传感器。
4. 用完先关闭串口监视器再开 02_Integrated 的 03_Start_with_USB_console.bat。G6 测试只观察串口监视器。恢复原版时断电拆扩展，选择 NeuroGripS3_OTG.ino 重新上传，两列应回到 -1。

离线编译的 FQBN 如下。这里只做 compile，不指定端口，不上传。

```
arduino-cli compile --fqbn esp32:esp32:esp32s3:UploadSpeed=115200,USBMode=hwcdc,CDCOnBoot=cdc,UploadMode=default NG1_FSR
```

两份新增固件只验证了编译，未烧录、未测真实 FSR 或 G6。禁止把台架版当作已完成的肌电程序。
