const tab=await eda.dmt_EditorControl.openDocument('a372c5986a443a69');
if(!await eda.dmt_EditorControl.activateDocument(tab)||!await eda.dmt_EditorControl.waitForDocumentReady(tab,30000))throw Error('P2 unavailable');
if((await eda.dmt_SelectControl.getCurrentDocumentInfo()).uuid!=='a372c5986a443a69')throw Error('wrong page');
if((await eda.sch_PrimitiveWire.getAll()).length)throw Error('P2 already has wires');
const groups=[
 ['VIN_24V',[100,560,470,560,470,450,500,450]],
 [null,[120,540,120,560]],[null,[190,535,190,560]],[null,[260,535,260,560]],
 [null,[330,535,330,560]],[null,[390,540,390,560]],[null,[450,540,450,560]],
 ['GND',[120,480,390,480]],
 [null,[120,500,120,480]],[null,[190,505,190,480]],[null,[260,505,260,480]],
 [null,[330,505,330,480]],[null,[390,500,390,480]],
 ['EN',[500,440,455,440,455,500,450,500]],
 [null,[455,440,425,440,425,375]],
 ['GND',[425,335,425,300,470,300,470,335]],
 ['RT_CLK',[500,430,480,430,480,375,470,375]],
 ['BOOT',[500,460,490,460,490,580,510,580]],
 ['BOOT_RC',[550,580,600,580]],
 ['SW',[600,460,680,460,730,460]],
 [null,[640,580,680,580,680,460]],
 [null,[720,360,680,360,680,460]],
 ['GND',[765,350,780,350,780,320,1020,320]],
 [null,[765,370,780,370,780,350]],
 ['VOUT_5V',[770,460,1100,460]],
 [null,[800,415,800,460]],[null,[855,415,855,460]],[null,[910,415,910,460]],
 [null,[965,415,965,460]],[null,[1020,415,1020,460]],[null,[1090,410,1090,460]],
 [null,[800,375,800,320]],[null,[855,375,855,320]],[null,[910,375,910,320]],
 [null,[965,375,965,320]],[null,[1020,375,1020,320]],
 ['FB_TOP',[1090,370,1090,350]],
 ['FB',[1090,310,1090,270]],
 ['GND',[1090,230,1090,210]],
 ['FB',[600,430,620,430]],
 ['COMP',[600,440,630,440,630,370,650,370]],
 ['COMP_RC',[650,330,650,295]],
 ['GND',[650,255,650,220]],
 ['COMP',[720,295,720,315]],
 ['GND',[720,255,720,230]],
 ['VOUT_5V',[880,290,880,310]],
 ['GND',[880,250,880,230]],
 ['VOUT_5V',[970,290,970,310]],
 ['FB',[970,250,970,230]],
 ['GND',[600,450,640,450,640,420]],
 ['GND',[600,470,620,470,620,490]]
];
const out=[];
for(let i=0;i<groups.length;i++){
 const [net,line]=groups[i];
 const p=await eda.sch_PrimitiveWire.create(line,net||undefined);
 if(!p)throw Error('wire '+i+' failed '+JSON.stringify(groups[i]));
 out.push([i,net,p.getState_PrimitiveId(),p.getState_Net()]);
}
const a=await eda.sch_SourceDocument.waitForPersistReady({projectId:'04414074ecaadb44452c739ab5682380ecb2917e7e752e207be2f647c8e7a33f'});
const b=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:60000});
if(!a.ok||!b.ok)throw Error('wire sync failed '+JSON.stringify({a,b}));
return {count:out.length,nets:[...new Set(out.map(x=>x[3]))],wires:(await eda.sch_PrimitiveWire.getAll()).length};
