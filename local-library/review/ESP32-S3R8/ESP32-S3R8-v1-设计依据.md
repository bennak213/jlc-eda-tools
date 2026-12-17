# ESP32-S3R8 设计依据

## 带八线 PSRAM 的无线最小系统与 UART 下载

更换存储器、改用 USB 或修改天线及 PCB 叠层时，复核存储电压、占用引脚、下载接口与射频匹配。

工程 仿真

## 资料

- Espressif S3 v2.2，封装、管脚与 p33–34 启动 https://documentation.espressif.com/esp32-s3_datasheet_en.pdf
- S3 硬件指南 PDF p8 图1、p10–17 供电、存储和射频 https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/esp-hardware-design-guidelines-en-master-esp32s3.pdf

## 应用条件与取舍

- S3R8 内置 8MB 八线 PSRAM，28 及 38–42 脚留给封装内存储，板外不接。GPIO45、46 下拉，GPIO0 为 BOOT。外供 3.3V，电源应满足发射峰值，建议至少 500mA 并留裕量。按住 BOOT、按下并释放 EN、再释放 BOOT，使用 3.3V TTL 串口。排针 1 为 VTref，2 接下载器 TX，3 接下载器 RX，4 接 GND。未加 USB。EN 10kΩ/1µF。VDD_SPI 输出给外部 W25Q64JVSSIQ，五路 0Ω 串联位，CS 直连。数字电源各 100nF，VDDA 1µF+10nF，射频电源串 2nH。主晶体 40MHz 负载 18pF×2，XTAL_P 串 24nH。RTC 32.768kHz 负载 6pF×2。两者按杂散约 3pF 初选，复核频偏与起振。芯片侧 CLC 初值 1.5pF、2.4nH、1.5pF，ANT 外接匹配好的 50Ω 天线。射频值需按实际 PCB 调谐，外部天线保护和天线端匹配在接口外实现。
- 用户确认采用独立模块，仅共用 GND。外部负载、控制、供电由网络标签或电源符号引出。本人已验收原理图，未做实物验证。

## 连接与选料

| 位号 | 料号 | 装配 | 依据 | 脚号 → 网络 |
| --- | --- | --- | --- | --- |
| U24 | C2913194 | 装配 | S3R8 内置 8MB 八线 PSRAM，28 及 38–42 脚留给封装内存储，板外不接。GPIO45、46 下拉，GPIO0 为 BOOT。外供 3.3V，电源应满足发射峰值，建议至少 500mA 并留裕量。按住 BOOT、按下并释放 EN、再释放 BOOT，使用 3.3V TTL 串口。排针 1 为 VTref，2 接下载器 TX，3 接下载器 RX，4 接 GND。未加 USB。EN 10kΩ/1µF。VDD_SPI 输出给外部 W25Q64JVSSIQ，五路 0Ω 串联位，CS 直连。数字电源各 100nF，VDDA 1µF+10nF，射频电源串 2nH。主晶体 40MHz 负载 18pF×2，XTAL_P 串 24nH。RTC 32.768kHz 负载 6pF×2。两者按杂散约 3pF 初选，复核频偏与起振。芯片侧 CLC 初值 1.5pF、2.4nH、1.5pF，ANT 外接匹配好的 50Ω 天线。射频值需按实际 PCB 调谐，外部天线保护和天线端匹配在接口外实现。 | 1 → S3_RF，2 → S3_V_RF，3 → S3_V_RF，4 → S3_EN，5 → S3_IO0/BOOT，6 → S3_IO1，7 → S3_IO2，8 → S3_IO3，9 → S3_IO4，10 → S3_IO5，11 → S3_IO6，12 → S3_IO7，13 → S3_IO8，14 → S3_IO9，15 → S3_IO10，16 → S3_IO11，17 → S3_IO12，18 → S3_IO13，19 → S3_IO14，20 → S3_3V3，21 → S3_OSC32I，22 → S3_OSC32O，23 → S3_IO17，24 → S3_IO18，25 → S3_IO19，26 → S3_IO20，27 → S3_IO21，28 → NC，29 → S3_V_SPI，30 → S3_FHD，31 → S3_FWP，32 → S3_FCS，33 → S3_FCLK，34 → S3_FQ，35 → S3_FD，36 → S3_IO48，37 → S3_IO47，38 → NC，39 → NC，40 → NC，41 → NC，42 → NC，43 → S3_IO38，44 → S3_IO39，45 → S3_IO40，46 → S3_3V3，47 → S3_IO41，48 → S3_IO42，49 → S3_TXD，50 → S3_RXD，51 → S3_IO45，52 → S3_IO46，53 → S3_XO，54 → S3_XI，55 → S3_3V3，56 → S3_3V3，57 → GND |
| C293 | C15850 | 装配 | 10µF 25V | 1 → S3_3V3，2 → GND |
| C294 | C1591 | 装配 | 100nF 50V | 1 → S3_3V3，2 → GND |
| C295 | C1591 | 装配 | 100nF 50V | 1 → S3_3V3，2 → GND |
| C296 | C15849 | 装配 | 1µF 50V | 1 → S3_3V3，2 → GND |
| C297 | C1589 | 装配 | 10nF 50V | 1 → S3_3V3，2 → GND |
| L6 | C18216 | 装配 | 2nH 900mA | 1 → S3_3V3，2 → S3_V_RF |
| C298 | C15850 | 装配 | 10µF 25V | 1 → S3_3V3，2 → GND |
| C299 | C15849 | 装配 | 1µF 50V | 1 → S3_3V3，2 → GND |
| C300 | C1591 | 装配 | 100nF 50V | 1 → S3_3V3，2 → GND |
| C301 | C1591 | 装配 | 100nF 50V | 1 → S3_V_RF，2 → GND |
| C302 | C15849 | 装配 | 1µF 50V | 1 → S3_V_SPI，2 → GND |
| C303 | C1591 | 装配 | 100nF 50V | 1 → S3_V_SPI，2 → GND |
| C304 | C1591 | 装配 | 100nF 50V | 1 → S3_V_SPI，2 → GND |
| U28 | C179171 | 装配 | W25Q64JVSSIQ，64Mbit QSPI，由 VDD_SPI 供电 | 1 → S3_FCS，2 → @Q，3 → @WP，4 → GND，5 → @D，6 → @CLK，7 → @HD，8 → S3_V_SPI |
| R226 | C21189 | 装配 | 0Ω | 1 → S3_FQ，2 → @Q |
| R227 | C21189 | 装配 | 0Ω | 1 → S3_FWP，2 → @WP |
| R228 | C21189 | 装配 | 0Ω | 1 → @D，2 → S3_FD |
| R229 | C21189 | 装配 | 0Ω | 1 → @CLK，2 → S3_FCLK |
| R230 | C21189 | 装配 | 0Ω | 1 → @HD，2 → S3_FHD |
| R231 | C25804 | 装配 | 10kΩ 1% | 1 → S3_3V3，2 → S3_EN |
| SW1 | C52175904 | 装配 | 常开瞬时按键，复位 | 1 → S3_EN，2 → GND |
| C305 | C15849 | 装配 | 1µF 50V | 1 → S3_EN，2 → GND |
| R232 | C25804 | 装配 | 10kΩ 1% | 1 → S3_3V3，2 → S3_IO0/BOOT |
| SW2 | C52175904 | 装配 | 常开瞬时按键，下载 | 1 → S3_IO0/BOOT，2 → GND |
| R233 | C25804 | 装配 | 10kΩ 1% | 1 → S3_IO45，2 → GND |
| R234 | C25804 | 装配 | 10kΩ 1% | 1 → S3_IO46，2 → GND |
| H4 | C2691448 | 装配 | 1 VTref 3.3V，2 MCU RX，3 MCU TX，4 GND | 1 → S3_3V3，2 → S3_RXD，3 → @TX，4 → GND |
| R235 | C23065 | 装配 | 499Ω 1% | 1 → @TX，2 → S3_TXD |
| C306 | C512801 | 装配 | 1.5pF C0G 0201 | 1 → S3_RF，2 → GND |
| L7 | C98042 | 装配 | 2.4nH 0201 | 1 → S3_RF，2 → S3_ANT |
| C307 | C512801 | 装配 | 1.5pF C0G 0201 | 1 → S3_ANT，2 → GND |
| X7 | C271641 | 装配 | 40MHz CL=12pF | 1 → @X，2 → GND，3 → S3_XO，4 → GND |
| C308 | C1647 | 装配 | 18pF C0G | 1 → @X，2 → GND |
| C309 | C1647 | 装配 | 18pF C0G | 1 → S3_XO，2 → GND |
| L8 | C167472 | 装配 | 24nH | 1 → S3_XI，2 → @X |
| X8 | C5366540 | 装配 | 32.768kHz CL=6pF | 1 → S3_OSC32I，2 → S3_OSC32O |
| C310 | C170142 | 装配 | 6pF C0G | 1 → S3_OSC32I，2 → GND |
| C311 | C170142 | 装配 | 6pF C0G | 1 → S3_OSC32O，2 → GND |

计划与提供的网表、物料清单核对一致。手册解读、图面、DRC 和实物性能需分别核实。
