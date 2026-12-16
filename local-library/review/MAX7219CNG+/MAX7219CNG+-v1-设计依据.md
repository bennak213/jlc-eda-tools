# MAX7219CNG+ 设计依据

## 共阴数码管扫描驱动

共阳、外驱、大尺寸或不同 LED 压降和目标电流时重新核对驱动和限流。

工程 仿真

## 资料

- Analog Devices Inc./Maxim Integrated MAX7219CNG+ · C29160 · MAX7219CNG+.pdf 第 12 页及引脚表

## 应用条件与取舍

- 标准 5V 共阴驱动，SEG 和 DIG 引出，ISET 选 27kΩ，0.1µF 和 10µF 旁路。按 LED 压降及热预算核定段电流。未采用第12页大尺寸外驱方案。
- 用户确认采用独立模块，仅共用 GND。外部负载、控制、供电由网络标签或电源符号引出。本人已验收原理图，未做实物验证。

## 连接与选料

| 位号 | 料号 | 装配 | 依据 | 脚号 → 网络 |
| --- | --- | --- | --- | --- |
| U10 | C29160 | 装配 | 标准 5V 共阴驱动，SEG 和 DIG 引出，ISET 选 27kΩ，0.1µF 和 10µF 旁路。按 LED 压降及热预算核定段电流。未采用第12页大尺寸外驱方案。 | 1 → MAX72_DIN，2 → MAX72_DIG0，3 → MAX72_DIG4，4 → GND，5 → MAX72_DIG6，6 → MAX72_DIG2，7 → MAX72_DIG3，8 → MAX72_DIG7，9 → GND，10 → MAX72_DIG5，11 → MAX72_DIG1，12 → MAX72_LOAD，13 → MAX72_CLK，14 → MAX72_SEGA，15 → MAX72_SEGF，16 → MAX72_SEGB，17 → MAX72_SEGG，18 → MAX72_ISET，19 → MAX72_5V，20 → MAX72_SEGC，21 → MAX72_SEGE，22 → MAX72_SEGDP，23 → MAX72_SEGD，24 → MAX72_DOUT |
| R77 | C22967 | 装配 | 27kΩ 1% | 1 → MAX72_5V，2 → MAX72_ISET |
| C106 | C1591 | 装配 | 100nF 50V | 1 → MAX72_5V，2 → GND |
| C107 | C15850 | 装配 | 10µF 25V | 1 → MAX72_5V，2 → GND |

计划与提供的网表、物料清单核对一致。手册解读、图面、DRC 和实物性能需分别核实。
