// Controlled directory and artifact responses only; no HTTP, database or model calls.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readPagePart} from '../web/viewer_state.mjs';
import {executionFlow} from '../web/execution_flow.mjs';

function browserWindow(t) {
  const previousWindow=globalThis.window;
  globalThis.window={matchMedia:()=>({matches:false})};
  t.after(()=>{if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;});
}
function view(directory,{stepFields={},readBody=async()=>assert.fail('No artifact read expected')}={}) {
  const buttons=[];
  const node=(tag,textContent=null)=>({tag,textContent,children:[],dataset:{},
    append(...children){this.children.push(...children);},replaceChildren(...children){this.children=children;},setAttribute(){}});
  const descendants=value=>[value,...value.children.flatMap(descendants)];
  const step={id:'step',run_id:'run',kind:'model',stage_code:'C3',state:'failed',seq:1,
    input_artifact_id:null,output_artifact_id:null,...stepFields};
  const root=executionFlow({run:{id:'run',state:'failed'},steps:[step],artifacts:directory.data,result:null,
    readStatus:{artifacts:directory},current:()=>true,onInspect:()=>{},readBody,
    ui:{node,button:(text,click)=>{const b=node('button',text);b.click=click;buttons.push(b);return b;},
      facts:()=>node('dl'),notice:text=>node('p',text),rawDetails:(value,title)=>Object.assign(node('details',title),{record:value}),
      resultCard:()=>node('div'),contentCard:()=>node('div')}});
  return {
    async open(name) {
      await buttons.find(button=>button.dataset.stepId===step.id).click();
      await buttons.filter(button=>button.textContent===name).at(-1).click();
    },
    texts:()=>descendants(root).map(value=>value.textContent).filter(value=>typeof value==='string'),
  };
}

test('failed and partial directories cannot become unsaved input, output or reply states',async t=>{
  browserWindow(t);
  for(const partial of [false,true]) {
    const directory=await readPagePart(async cursor=>{
      if(partial&&!cursor)return {items:[{id:'unrelated',run_id:'run'}],next_cursor:'next'};
      throw new Error('controlled-directory-read-error');
    });
    const page=view(directory);
    for(const tab of ['提示词','输入','输出','模型原答']) {
      await page.open(tab);
      const texts=page.texts();
      assert.ok(texts.some(text=>text.includes('controlled-directory-read-error')));
      assert.ok(texts.some(text=>text.includes('尚不能确认')));
      assert.ok(!texts.some(text=>text.includes('这一步没有保存')||text==='原件中未找到该次模型的原始正文。'));
    }
  }
});

test('a complete empty directory distinguishes absent artifacts from unresolved saved IDs',async t=>{
  browserWindow(t);
  const directory=await readPagePart(async()=>({items:[],next_cursor:null}));
  const absent=view(directory);
  for(const [tab,role] of [['输入','输入'],['输出','输出']]) {
    await absent.open(tab);
    assert.ok(absent.texts().includes(`这一步没有保存独立${role}原件。`));
  }
  const referenced=view(directory,{stepFields:{input_artifact_id:'input',output_artifact_id:'output'}});
  for(const tab of ['提示词','输入','输出','模型原答']) {
    await referenced.open(tab);
    const texts=referenced.texts();
    assert.ok(texts.some(text=>text.includes('已记录')&&text.includes('引用')&&text.includes('未读到')));
    assert.ok(!texts.some(text=>text.includes('这一步没有保存')||text==='原件中未找到该次模型的原始正文。'));
  }
});

test('known step references remain readable when the artifact directory is incomplete',async t=>{
  browserWindow(t);
  const input={id:'input',run_id:'run',step_id:'step',case_id:'case',content_url:'/saved-input'};
  const output={id:'output',run_id:'run',step_id:'step',case_id:'case',content_url:'/saved-output'};
  const request={payload:{body:{messages:[{role:'user',content:'saved input'}]}}};
  const response={payload:{raw:{choices:[{index:0,finish_reason:'stop',message:{content:'saved reply'}}]}}};
  const originals=JSON.stringify([request,response]),reads=[];
  const directory=await readPagePart(async cursor=>{
    if(!cursor)return {items:[{id:'unrelated',run_id:'run'}],next_cursor:'next'};
    throw new Error('controlled-later-page-error');
  });
  const refs=[input,output].map(artifact=>({role:artifact.id,artifact_id:artifact.id,run_id:'run',
    subject_type:'case',subject_id:'case',content_url:artifact.content_url}));
  const page=view(directory,{stepFields:{input_artifact_id:input.id,output_artifact_id:output.id,artifact_refs:refs},
    readBody:async url=>{
      reads.push(url);const artifact=url===input.content_url?input:output;
      assert.ok([input.content_url,output.content_url].includes(url));
      return {data:{artifact,availability:'available',content_json:artifact===input?request:response}};
    }});
  for(const [tab,expected] of [['提示词','saved input'],['输入',JSON.stringify(request,null,2)],
    ['输出',JSON.stringify(response,null,2)],['模型原答','saved reply']]) {
    await page.open(tab);
    assert.ok(page.texts().includes(expected));
    assert.ok(page.texts().some(text=>text.includes('controlled-later-page-error')));
    assert.ok(!page.texts().some(text=>text.includes('这一步没有保存')));
  }
  assert.deepEqual(reads,[input.content_url,output.content_url]);
  assert.equal(JSON.stringify([request,response]),originals);
});
