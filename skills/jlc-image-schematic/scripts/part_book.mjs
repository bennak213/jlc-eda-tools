// Render an empty maintenance workbook, or apply a verified queue transition to a saved copy.
import fs from "node:fs/promises";
import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";
import {join} from "node:path";
const [config,target,modules]=process.argv.slice(2);
const req=createRequire(join(modules,"parts.cjs"));
const {Workbook,FileBlob,SpreadsheetFile}=await import(pathToFileURL(req.resolve("@oai/artifact-tool")));
const {source,headers,tables,inbox,errors,preview,depths}=JSON.parse(await fs.readFile(config,"utf8"));
const wb=source?await SpreadsheetFile.importXlsx(await FileBlob.load(source)):Workbook.create();
const scheme={
  "常用清单":["PendingParts","待整理的立创编号",[22,54,32],"在 B 列填写编号。保存并关闭后，告诉我“整理常用清单”。"],
  "电阻":["Resistors","电阻选型表",[16,14,14,16,21,21,24,19,17,15,25,17]],
  "电容":["Capacitors","电容选型表",[16,15,15,14,14,22,24,19,17,15,25,17]],
  "电感":["Inductors","电感选型表",[16,15,16,16,16,12,22,24,19,17,15,25,17]],
  "其他器件":["OtherParts","其他器件选型表",[16,23,21,58,25,26,19,17,15,25,17]]
};
const sheets=Object.keys(headers).map(name=>source?wb.worksheets.getItem(name):wb.worksheets.add(name));
const font={name:"Helvetica Neue",size:10,color:"#233B50"};
const letter=i=>String.fromCharCode(66+i);
const lines={style:"thin",color:"#DCE6E9"};
const textWidth=x=>[...String(x??"")].reduce((n,t)=>n+(t.charCodeAt(0)>255?2:1),0);
function height(row,widths){
  const lines=Math.max(...row.map((v,i)=>String(v??"").split("\n").reduce((n,x)=>n+Math.max(1,Math.ceil(textWidth(x)/(widths[i]-3))),0)));
  return lines<=1?14:Math.min(400,16*lines+3);
}
function literal(value){
  return typeof value==="string" && value.startsWith("=")?"'"+value:value;
}
for (const [index,sh] of sheets.entries()){
  const name=sh.name, labels=headers[name];
  const [tableName,title,widths,hint]=scheme[name], end=letter(labels.length-1);
  const isInbox=index===0;
  const data=isInbox?null:tables[name];
  const total=isInbox?200:Math.max(depths?.[name]||15,data.length);
  const last=5+total;
  const r=addr=>sh.getRange(addr);
  if(!source){
    sh.showGridLines=false;
    sh.freezePanes.freezeRows(5);
    sh.tabColor=isInbox?"#233B50":"#336B87";
    const area=r("A1:"+end+last);
    area.format.font=font;
    area.format.verticalAlignment="center";
    area.format.rowHeight=14;
    r("A1").format.columnWidth=2.83203125;
    widths.forEach((w,i)=>sh.getCell(0,i+1).format.columnWidth=w);
    r("A5").values=[["x"]];
    r("A5").format.font={...font,color:"#738999"};
    sh.mergeCells("B2:"+end+"2");
    r("B2").values=[[title]];
    r("B2").format.font={...font,bold:true,size:14};
    r("B2:"+end+"2").format.rowHeight=23;
    r("B2:"+end+"2").format.borders={bottom:{style:"thin",color:"#336B87"}};
    r("B3").values=[[name]];
    r("B3").format.font={...font,bold:true,color:"#336B87"};
    sh.mergeCells("C3:"+(isInbox?"D":"I")+"3");
    r("C3").values=[[hint||"参考单价取自查询当日的立创商城商品页。实际成交价随采购数量变化。"]];
    r("B5:"+end+"5").values=[labels];
    const table=sh.tables.add("B5:"+end+last,true,tableName);
    table.style="TableStyleLight1";
    table.showBandedRows=false;
    table.showFilterButton=true;
    r("B5:"+end+"5").format={fill:"#F2F2F2",font:{...font,bold:true},horizontalAlignment:"center",verticalAlignment:"center",rowHeight:14};
  }else if(total>depths[name]){
    sh.tables.items[0].rows.add(null,Array.from({length:total-depths[name]},()=>Array(labels.length).fill(null)));
  }
  const body=r("B6:"+end+last);
  body.clear({applyTo:"contents"});
  body.format.font=font;
  body.format.verticalAlignment="center";
  body.format.rowHeight=14;
  body.format.borders={insideHorizontal:lines};
  body.format.wrapText=true;
  r("B6:B"+last).setNumberFormat("@");
  if(isInbox){
    const values=[],formulas=[];
    for(let n=6;n<=last;n++){
      const [id,note]=inbox[n]||[null,null];
      values.push([literal(id),literal(note)]);
      const key="UPPER(TRIM($B"+n+"))", digits="MID("+key+",2,32)";
      const check='OR(LEFT('+key+',1)<>"C",LEN('+key+')>13,IFERROR(TEXT(VALUE('+digits+'),"0"),"")<>'+digits+',LEN('+key+')<2,MID('+key+',2,1)="0")';
      let status='IF(COUNTIFS($B$6:$B$205,$B'+n+')>1,"重复，整理时合并","待整理")';
      const normalized=String(id||"").trim().toUpperCase();
      if(errors[n] && /^C[1-9][0-9]{0,11}$/.test(normalized))
        status='IF('+key+'="'+normalized+'","未匹配，保留待查",'+status+')';
      formulas.push(['=IF($B'+n+'="","",IF('+check+',"请核对编号",'+status+'))']);
      if(id||note)r("B"+n+":D"+n).format.rowHeight=height([id,note],widths);
    }
    r("B6:C"+last).values=values;
    r("D6:D"+last).formulas=formulas;
    r("B6:B"+last).format.fill="#FFF2CC";
    r("B6:B"+last).format.font={...font,color:"#0000FF",bold:true};
    r("C6:C"+last).format.font={...font,color:"#0000FF"};
    r("D6:D"+last).format.horizontalAlignment="center";
    if(!source)r("D6:D"+last).conditionalFormats.addCustom('AND($B6<>"",$D6<>"待整理")',{fill:"#FCE4D6",font:{color:"#963E18",bold:true}});
  }else{
    const column=label=>letter(labels.indexOf(label));
    const col=label=>r(column(label)+"6:"+column(label)+last);
    if(data.length)r("B6:"+end+(5+data.length)).values=data.map(item=>labels.map(label=>literal(item.fields[label]??null)));
    r("B6:B"+last).format.font={...font,bold:true};
    r("C6:C"+last).format.font={...font,bold:true,color:"#164C62"};
    if(name==="电容")col("耐压 (V)").format.horizontalAlignment="center";
    col("参考单价 (元)").setNumberFormat('0.0000####');
    col("参考单价 (元)").format.fill="#EBF4F6";
    col("参考单价 (元)").format.font={...font,bold:true,color:"#164C62"};
    col("参考单价 (元)").format.horizontalAlignment="right";
    col("查询日期").setNumberFormat("yyyy-mm-dd");
    col("查询日期").format.horizontalAlignment="center";
    col("选用规则").format.horizontalAlignment="center";
    if(!source){
      col("选用规则").conditionalFormats.add("containsText",{text:"首选",format:{fill:"#DAEEE7",font:{color:"#176046",bold:true}}});
      col("选用规则").conditionalFormats.add("containsText",{text:"仅备选",format:{fill:"#E4EDF6",font:{color:"#204E70"}}});
      col("参考单价 (元)").conditionalFormats.add("containsText",{text:"待查",format:{fill:"#FCE4D6",font:{color:"#963E18"}}});
    }
    data.forEach((item,i)=>{
      const row=i+6;
      r("B"+row+":"+end+row).format.rowHeight=height(labels.map(k=>item.fields[k]),widths);
      if(item.url)r(end+row).format.font={...font,color:"#12628D",underline:"single"};
    });
  }
}
wb.recalculate();
if(preview){
  console.log((await wb.inspect({kind:"table",range:"常用清单!B5:D9",include:"values,formulas",tableMaxRows:5,tableMaxCols:3,maxChars:400})).ndjson);
  console.log((await wb.inspect({kind:"match",searchTerm:"#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!",options:{useRegex:true,maxResults:8},maxChars:300})).ndjson);
  for(const sh of sheets){
    const pic=await wb.render({sheetName:sh.name,range:"A1:"+letter(headers[sh.name].length-1)+"10",scale:1,format:"png"});
    await fs.writeFile(join(preview,sh.name+".png"),new Uint8Array(await pic.arrayBuffer()));
  }
}
await (await SpreadsheetFile.exportXlsx(wb)).save(target);
