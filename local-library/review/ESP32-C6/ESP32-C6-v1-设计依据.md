# ESP32-C6 设计依据

## 无线最小系统与 UART 下载

换用内置闪存封装、自动下载接口或不同天线时，复核引脚、GPIO8/GPIO9 启动电平与射频匹配。

工程 仿真

## 资料

- Espressif C6 v1.6，QFN40 管脚与 p34 启动 https://documentation.espressif.com/esp32-c6_datasheet_en.pdf
- C6 硬件指南 PDF p7 图1、p9–15 供电、Flash 和射频 https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32c6/esp-hardware-design-guidelines-en-master-esp32c6.pdf

## 应用条件与取舍

- C6 QFN40 外置 Flash，GPIO8 拉高，GPIO9 为 BOOT。RF 采用 CLCCL，后级 10pF 和 8.2nH 仅为调试初值。外供 3.3V，电源应满足发射峰值，建议至少 500mA 并留裕量。按住 BOOT、按下并释放 EN、再释放 BOOT，使用 3.3V TTL 串口。排针 1 为 VTref，2 接下载器 TX，3 接下载器 RX，4 接 GND。未加 USB。EN 10kΩ/1µF。VDD_SPI 输出给外部 W25Q64JVSSIQ，五路 0Ω 串联位，CS 直连。数字电源各 100nF，VDDA 1µF+10nF，射频电源串 2nH。主晶体 40MHz 负载 18pF×2，XTAL_P 串 24nH。RTC 32.768kHz 负载 6pF×2。两者按杂散约 3pF 初选，复核频偏与起振。芯片侧 CLC 初值 1.5pF、2.4nH、1.5pF，ANT 外接匹配好的 50Ω 天线。射频值需按实际 PCB 调谐，外部天线保护和天线端匹配在接口外实现。
- 用户确认采用独立模块，仅共用 GND。外部负载、控制、供电由网络标签或电源符号引出。本人已验收原理图，未做实物验证。

## 连接与选料

| 位号 | 料号 | 装配 | 依据 | 脚号 → 网络 |
| --- | --- | --- | --- | --- |
| U25 | C5364646 | 装配 | C6 QFN40 外置 Flash，GPIO8 拉高，GPIO9 为 BOOT。RF 采用 CLCCL，后级 10pF 和 8.2nH 仅为调试初值。外供 3.3V，电源应满足发射峰值，建议至少 500mA 并留裕量。按住 BOOT、按下并释放 EN、再释放 BOOT，使用 3.3V TTL 串口。排针 1 为 VTref，2 接下载器 TX，3 接下载器 RX，4 接 GND。未加 USB。EN 10kΩ/1µF。VDD_SPI 输出给外部 W25Q64JVSSIQ，五路 0Ω 串联位，CS 直连。数字电源各 100nF，VDDA 1µF+10nF，射频电源串 2nH。主晶体 40MHz 负载 18pF×2，XTAL_P 串 24nH。RTC 32.768kHz 负载 6pF×2。两者按杂散约 3pF 初选，复核频偏与起振。芯片侧 CLC 初值 1.5pF、2.4nH、1.5pF，ANT 外接匹配好的 50Ω 天线。射频值需按实际 PCB 调谐，外部天线保护和天线端匹配在接口外实现。 | 1 → C6_RF，2 → C6_V_RF，3 → C6_V_RF，4 → C6_EN，5 → C6_3V3，6 → C6_OSC32I，7 → C6_OSC32O，8 → C6_IO2，9 → C6_IO3，10 → C6_IO4，11 → C6_IO5，12 → C6_IO6，13 → C6_IO7，14 → C6_IO8，15 → C6_IO9/BOOT，16 → C6_IO10，17 → C6_IO11，18 → C6_IO12，19 → C6_IO13，20 → C6_FCS，21 → C6_FQ，22 → C6_FWP，23 → C6_V_SPI，24 → C6_FHD，25 → C6_FCLK，26 → C6_FD，27 → C6_IO15，28 → C6_3V3，29 → C6_TXD，30 → C6_RXD，31 → C6_IO18，32 → C6_IO19，33 → C6_IO20，34 → C6_IO21，35 → C6_IO22，36 → C6_IO23，37 → C6_3V3，38 → C6_XO，39 → C6_XI，40 → C6_3V3，41 → GND |
| C323 | C15850 | 装配 | 10µF 25V | 1 → C6_3V3，2 → GND |
| C324 | C1591 | 装配 | 100nF 50V | 1 → C6_3V3，2 → GND |
| C325 | C1591 | 装配 | 100nF 50V | 1 → C6_3V3，2 → GND |
| C326 | C15849 | 装配 | 1µF 50V | 1 → C6_3V3，2 → GND |
| C327 | C1589 | 装配 | 10nF 50V | 1 → C6_3V3，2 → GND |
| L11 | C18216 | 装配 | 2nH 900mA | 1 → C6_3V3，2 → C6_V_RF |
| C328 | C15850 | 装配 | 10µF 25V | 1 → C6_3V3，2 → GND |
| C329 | C15849 | 装配 | 1µF 50V | 1 → C6_3V3，2 → GND |
| C330 | C1591 | 装配 | 100nF 50V | 1 → C6_3V3，2 → GND |
| C331 | C1591 | 装配 | 100nF 50V | 1 → C6_V_RF，2 → GND |
| C332 | C15849 | 装配 | 1µF 50V | 1 → C6_V_SPI，2 → GND |
| C333 | C1591 | 装配 | 100nF 50V | 1 → C6_V_SPI，2 → GND |
| C334 | C1591 | 装配 | 100nF 50V | 1 → C6_V_SPI，2 → GND |
| U29 | C179171 | 装配 | W25Q64JVSSIQ，64Mbit QSPI，由 VDD_SPI 供电 | 1 → C6_FCS，2 → @Q，3 → @WP，4 → GND，5 → @D，6 → @CLK，7 → @HD，8 → C6_V_SPI |
| R241 | C21189 | 装配 | 0Ω | 1 → C6_FQ，2 → @Q |
| R242 | C21189 | 装配 | 0Ω | 1 → C6_FWP，2 → @WP |
| R243 | C21189 | 装配 | 0Ω | 1 → @D，2 → C6_FD |
| R244 | C21189 | 装配 | 0Ω | 1 → @CLK，2 → C6_FCLK |
| R245 | C21189 | 装配 | 0Ω | 1 → @HD，2 → C6_FHD |
| R246 | C25804 | 装配 | 10kΩ 1% | 1 → C6_3V3，2 → C6_EN |
| SW3 | C52175904 | 装配 | 常开瞬时按键，复位 | 1 → C6_EN，2 → GND |
| C335 | C15849 | 装配 | 1µF 50V | 1 → C6_EN，2 → GND |
| R247 | C25804 | 装配 | 10kΩ 1% | 1 → C6_3V3，2 → C6_IO9/BOOT |
| SW4 | C52175904 | 装配 | 常开瞬时按键，下载 | 1 → C6_IO9/BOOT，2 → GND |
| R248 | C25804 | 装配 | 10kΩ 1% | 1 → C6_3V3，2 → C6_IO8 |
| H5 | C2691448 | 装配 | 1 VTref 3.3V，2 MCU RX，3 MCU TX，4 GND | 1 → C6_3V3，2 → C6_RXD，3 → @TX，4 → GND |
| R249 | C23065 | 装配 | 499Ω 1% | 1 → @TX，2 → C6_TXD |
| C336 | C512801 | 装配 | 1.5pF C0G 0201 | 1 → C6_RF，2 → GND |
| L12 | C98042 | 装配 | 2.4nH 0201 | 1 → C6_RF，2 → @MATCH |
| C337 | C512801 | 装配 | 1.5pF C0G 0201 | 1 → @MATCH，2 → GND |
| C338 | C76921 | 装配 | 10pF C0G 0201 | 1 → @MATCH，2 → C6_ANT |
| L13 | C98047 | 装配 | 8.2nH 0201 | 1 → C6_ANT，2 → GND |
| X9 | C271641 | 装配 | 40MHz CL=12pF | 1 → @X，2 → GND，3 → C6_XO，4 → GND |
| C339 | C1647 | 装配 | 18pF C0G | 1 → @X，2 → GND |
| C340 | C1647 | 装配 | 18pF C0G | 1 → C6_XO，2 → GND |
| L14 | C167472 | 装配 | 24nH | 1 → C6_XI，2 → @X |
| X10 | C5366540 | 装配 | 32.768kHz CL=6pF | 1 → C6_OSC32I，2 → C6_OSC32O |
| C341 | C170142 | 装配 | 6pF C0G | 1 → C6_OSC32I，2 → GND |
| C342 | C170142 | 装配 | 6pF C0G | 1 → C6_OSC32O，2 → GND |

计划与提供的网表、物料清单核对一致。手册解读、图面、DRC 和实物性能需分别核实。
