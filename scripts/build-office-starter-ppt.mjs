import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const RUNTIME = 'C:/Users/chenh/.cache/codex-runtimes/codex-primary-runtime/dependencies';
process.env.RUNTIME_NODE_MODULES = path.join(RUNTIME,'node/node_modules');
const SKILL = 'C:/Users/chenh/.codex/plugins/cache/openai-primary-runtime/presentations/26.1011.11113/skills/presentations';
const {Presentation, PresentationFile} = await import(pathToFileURL(path.join(RUNTIME,'node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs')).href);
const {finalizePresentation} = await import(pathToFileURL(path.join(SKILL,'container_tools/artifact_tool_utils.mjs')).href);
const workspaceDir = path.resolve('data/office-starter-build');
const destination = path.resolve('templates/office-starter/v1');
const buildTag = Date.now();
await fs.mkdir(workspaceDir,{recursive:true});
await fs.mkdir(path.join(workspaceDir,'final'),{recursive:true});
const specs = JSON.parse(await fs.readFile(path.join(destination,'spec.json'),'utf8'));
for(const spec of specs){
  const presentation = Presentation.create({slideSize:{width:1280,height:720}});
  for(const [index,item] of spec.slides.entries()){
    const slide = presentation.slides.add();slide.background.fill=spec.theme==='slate'?'#F5F7FB':'#F3F8F5';
    const add=(name,text,x,y,w,h,size,bold=false)=>{
      const shape=slide.shapes.add({geometry:'textbox',name,position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
      shape.text=text;shape.text.style={typeface:'Microsoft YaHei',fontSize:size,bold,color:'#18372E',autoFit:'none',wrap:'square'};
      return shape;
    };
    add('WB:title',item.title,74,index===0?110:50,1120,106,index===0?48:42,true);
    const base=index===0?280:235;
    for(const [i,label] of item.labels.entries()){
      add('WB:label:'+i,label,80,base+i*115,1090,48,20,true);
      add('WB:body:'+i,'【'+label+'】',80,base+50+i*115,1090,80,26);
    }
    add('WB:footer',spec.name,80,678,600,24,14);
    add('WB:page',`${index+1} / ${spec.slides.length}`,1150,678,85,24,14);
  }
  const candidate=path.join(workspaceDir,spec.id+'-draft.pptx');
  await (await PresentationFile.exportPptx(presentation)).save(candidate);
  const finalBuild=path.join(workspaceDir,'final',`${spec.id}-${buildTag}.pptx`);
  await finalizePresentation({workspaceDir,candidatePath:candidate,finalPath:finalBuild,
    pythonExecutable:path.join(RUNTIME,'python/python.exe'),explicitTotalSlideCount:spec.slides.length,
    integrityValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_package_integrity.py'),
    layoutValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_layout_geometry.py'),
    layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit'],
    fontPolicy:{basis:'design',families:['Microsoft YaHei']},verifyArtifactToolImport:true,
    receiptPath:path.join(workspaceDir,`${spec.id}-${buildTag}-validation.json`)});
  await fs.copyFile(finalBuild,path.join(destination,spec.id+'.pptx'));
  const previews=path.join(workspaceDir,spec.id);await fs.mkdir(previews,{recursive:true});
  for(const [i,slide] of presentation.slides.items.entries()){
    const blob=await presentation.export({slide,format:'png',scale:1});
    await fs.writeFile(path.join(previews,`slide-${i+1}.png`),new Uint8Array(await blob.arrayBuffer()));
  }
  console.log(`${spec.id}: ${spec.slides.length} slides exported and validated`);
}
