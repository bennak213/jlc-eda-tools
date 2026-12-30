"""One functional section per catalogue item. A saved choice takes precedence."""
import re

CATEGORIES = {
    "dcdc": "DC-DC 开关电源",
    "ldo": "LDO 线性稳压",
    "battery": "充电与电池管理",
    "mcu": "主控与无线模块",
    "interface": "接口",
    "communication": "通信",
    "analog": "模拟与数据转换",
    "driver": "驱动与功率器件",
    "sensor": "传感器",
    "other": "其他 / 待分类",
}

# Do not classify by brand alone. For multifunction parts prefer the primary use.
MODELS = {
    "battery": r"IP(?:2326|5306|5310|5328|5356)|TP(?:405[467]|5100)|MCP738|BQ(?:24|25|27|29|40|76)|DW01",
    "ldo": r"ME6211|(?:AMS|LM|LD|AP|AZ|NCP|TLV|REG)1117|XC620[6-9]|HT7[135]\d\d|"
           r"TLV(?:700|702|703|755|757)|TPS(?:7A|73[67]|78[012])|RT9193|MCP170[023]|MIC5219",
    "dcdc": r"TPS(?:630|631|55288|54[0-9]|56[0-9]|61[0-9]|62[0-9])|XL(?:1509|4015|6009)|"
            r"LM(?:2596|2576|2675|2678|2731)|MP(?:1584|2307|2315|2359)|MT3608|SY8(?:008|109|209)|RT8059",
    "mcu": r"(?:STM|GD|CH)32[A-Z]\d|STM8|ESP(?:32|8266|8285)|RP(?:2040|2350)|"
           r"ATMEGA|ATTINY|STC(?:8|12|15|89)|NRF(?:51|52|53|54)|MSP430|PIC(?:12|16|18|24|32)",
    "interface": r"(?:USB[-_ ]*)?TYPE[-_ ]?C(?:[-_ (]|\d|$)|USB[-_ ]C(?:[-_ (]|\d|$)|"
                 r"(?:PCA|TCA)95\d\d|PCF857[45]|MCP23[01](?:08|17)",
    "communication": r"MAX(?:232|3232|34[89]\d|48[357]|3051)|CH(?:340|341|343|9102)|CP210|"
                     r"SN65HVD|SP(?:2[03]2|3232|3485)|MCP25(?:15|51)|W5[15]00|FT232|"
                     r"(?:GM|UT|TRS)3232|(?:SIT|ISO|TJA|TCAN|CA-IF)10\d\d|SIT3051|"
                     r"LAN87\d\d|RTL82\d\d",
    "analog": r"ADS\d|HX711|INA\d|LM(?:358|324|393|386|2904)|MCP(?:4725|600[124])|"
              r"TL0(?:7|8)[124]|NE55[56]|PAM8403|OPA\d",
    "driver": r"DRV\d|ULN(?:2003|2803)|TB6612|L29[38]|MAX72[12]\d|TM16(?:37|38)|IRF[0-9A-Z]|AO34[01]\d",
    "sensor": r"(?:BME|BMP|SHT|AHT|DHT|MPU|ICM|LIS|BH17|DS18B|HDC|VL53L)\d",
}

# Supplier metadata can help when there is no recognised model prefix.
DESCRIPTIONS = {
    "battery": r"battery (?:charg|management|protect)|power bank|锂电|电池管理|充电管理",
    "ldo": r"\bLDOs?\b|low.dropout|linear voltage regulator|线性稳压|低压差",
    "dcdc": r"DC[- /]?DC|(?:buck|boost|switching) (?:converter|regulator)|开关稳压|升降压",
    "mcu": r"microcontrollers?|\bMCUs?\b|wireless modules?|微控制器|单片机|无线模块",
    "interface": r"连接器|接插件|母座|公座|排针|排母|接线端子|端口扩展|I/?O\s*扩展|"
                 r"\b(?:connectors?|receptacles?|sockets?|I/?O expanders?)\b",
    "communication": r"\b(?:RS[- ]?(?:232|422|485)|transceivers?|ethernet PHY|CAN controllers?|"
                     r"USB[- ](?:to[- ])?(?:UART|serial))\b|收发器|串口芯片|USB\s*转\s*(?:串口|UART)|"
                     r"以太网|CAN\s*控制器|通信芯片|通讯芯片",
    "sensor": r"\bsensors?\b|传感器",
    "analog": r"amplifiers?|comparators?|data converters?|\b(?:ADC|DAC)s?\b|放大器|比较器|数据转换",
    "driver": r"\b(?:MOSFETs?|IGBTs?|drivers?|transistors?)\b|驱动器|场效应管|三极管",
}


def classify(model, part="", description=""):
    for key, pattern in MODELS.items():
        if any(re.match(pattern, name, re.I) for name in (model, part)):
            return key
    for key, pattern in DESCRIPTIONS.items():
        if re.search(pattern, description, re.I):
            return key
    return "interface" if re.search(r"\binterface ICs?\b|接口芯片",description,re.I) else "other"


def checked(value):
    if not isinstance(value, str) or value not in CATEGORIES:
        raise ValueError("请选择有效的元件板块")
    return value
