import test from 'node:test';
import assert from 'node:assert/strict';
import {executionFlow} from '../web/execution_flow.mjs';
import {artifactContent} from '../web/artifact_content.mjs';

const node=(tag,textContent=null)=>({tag,textContent,children:[],dataset:{},
  append(...children){this.children.push(...children);},replaceChildren(...children){this.children=children;},setAttribute(){}});
const descendants=value=>[value,...value.children.flatMap(descendants)];
const ui={node,facts:rows=>Object.assign(node('dl'),{rows}),notice:text=>node('p',text),
  rawDetails:(record,title)=>Object.assign(node('details',title),{record}),resultCard:()=>node('div'),
  download:bytes=>Object.assign(node('button','下载完整 HTTP 响应'),{bytes})};

test('model prompt and reply inspect the saved Responses wire shape for all subjects',async t=>{
  const previousWindow=globalThis.window;
  globalThis.window={matchMedia:()=>({matches:false})};
  t.after(()=>{if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;});
  for(const subjectType of ['alert','incident','case'])for(const hasText of [true,false]) {
    const buttons=[],reads=[];
    const run={id:'controlled-run',state:'failed',[`${subjectType}_id`]:'controlled-subject'};
    const step={id:'controlled-step',run_id:run.id,kind:'model',stage_code:subjectType==='case'?'C3':subjectType==='alert'?'A':'I',
      state:'failed',seq:1,error:{code:'model_output_incomplete'},input_artifact_id:'request',output_artifact_id:'response'};
    const request={input:[{role:'system',content:'controlled instruction'},{role:'user',content:'controlled input'}],
      text:{format:{type:'json_schema',name:'controlled',schema:{type:'object'}}},stream:false};
    const original={object:'response',status:'incomplete',incomplete_details:{reason:'max_output_tokens'},
      error:{code:'controlled-provider-error'},output:[{type:'reasoning',summary:[{text:'not-a-reply'}]},
        {type:'message',role:'assistant',status:'incomplete',content:hasText?[{type:'output_text',text:'controlled partial reply'}]:[]}]};
    const wrap=value=>subjectType==='case'?{payload:value}:value;
    const saved={request:wrap({body:request}),response:wrap({raw:original,validation_error:step.error.code})};
    const before=JSON.stringify(saved);
    const artifacts=Object.keys(saved).map(id=>({id,run_id:run.id,step_id:step.id,kind:`model_${id}`,content_url:`/${id}`}));
    const root=executionFlow({run,steps:[step],artifacts,result:null,current:()=>true,onInspect:()=>{},
      readBody:async url=>{reads.push(url);const artifact=artifacts.find(a=>a.content_url===url);
        return {data:{artifact,availability:'available',content_json:saved[artifact.id]}};},
      ui:{...ui,contentCard:()=>node('div'),button:(text,click)=>{
        const value=node('button',text);value.click=click;buttons.push(value);return value;}}});
    await buttons.find(b=>b.dataset.stepId===step.id).click();
    assert.ok(descendants(root).some(item=>item.tag==='pre'&&item.textContent.includes(step.error.code)));
    await buttons.findLast(b=>b.textContent==='提示词').click();
    let visible=descendants(root),texts=visible.map(item=>item.textContent);
    for(const message of request.input)assert.ok(texts.includes(message.content));
    assert.ok(texts.includes(JSON.stringify(request.text.format,null,2)));
    await buttons.findLast(b=>b.textContent==='模型原答').click();
    visible=descendants(root);texts=visible.map(item=>item.textContent);
    const rows=visible.flatMap(item=>item.rows??[]),prefix=subjectType==='case'?'$.payload.raw':'$.raw';
    assert.equal(texts.includes('controlled partial reply'),hasText);
    assert.ok(!texts.includes('not-a-reply'));
    for(const pair of [['响应状态','incomplete'],['未完成原因','max_output_tokens'],
      ['响应错误代码','controlled-provider-error'],['消息状态','incomplete'],
      hasText?['原答位置',`${prefix}.output[1].content[0].text`]:['消息位置',`${prefix}.output[1]`]])
      assert.ok(rows.some(row=>JSON.stringify(row)===JSON.stringify(pair)));
    assert.equal(texts.includes('已保存模型响应，但没有可直接显示的正文；请展开完整响应查看。'),!hasText);
    assert.ok(!texts.some(text=>typeof text==='string'&&text.includes('no_response')));
    assert.ok(!rows.some(([key])=>['结束原因','模型结束原因','原答序号'].includes(key)));
    assert.ok(visible.some(item=>item.record===original&&item.textContent==='完整模型响应（原件）'));
    assert.deepEqual(reads,['/request','/response']);
    assert.equal(JSON.stringify(saved),before);
  }
});

test('complete artifact entry uses the same Responses preview and retains original download',()=>{
  for(const hasText of [true,false]) {
    const original={object:'response',status:'completed',output:[{type:'message',role:'assistant',status:'completed',
      content:hasText?[{type:'output_text',text:'controlled saved reply'}]:[]}]};
    const data={availability:'available',content_json:{payload:{raw:original,validation_error:'controlled-validation-error'}}};
    const raw=JSON.stringify(data,null,2),root=artifactContent(data,raw,'完整原件',ui),visible=descendants(root);
    assert.equal(visible.some(item=>item.tag==='pre'&&item.textContent==='controlled saved reply'),hasText);
    assert.ok(visible.some(item=>item.rows?.some(([key,value])=>key==='响应状态'&&value==='completed')));
    assert.ok(visible.some(item=>item.rows?.some(([key,value])=>key==='消息状态'&&value==='completed')));
    assert.equal(visible.some(item=>item.textContent==='已保存模型响应，但没有可直接显示的正文；请展开完整原件查看。'),!hasText);
    assert.ok(visible.some(item=>item.record===data.content_json));
    assert.ok(visible.some(item=>item.record===data));
    assert.equal(visible.find(item=>item.textContent==='下载完整 HTTP 响应').bytes,raw);
    assert.equal(JSON.stringify(data,null,2),raw);
  }
});
