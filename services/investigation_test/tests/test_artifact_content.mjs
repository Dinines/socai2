import test from 'node:test';
import assert from 'node:assert/strict';
import {artifactContent} from '../web/artifact_content.mjs';

test('complete artifact view keeps saved responses, errors and exact downloads inspectable',()=>{
  const node=(tag,textContent=null)=>({tag,textContent,children:[],append(...children){this.children.push(...children);}});
  const descendants=value=>[value,...value.children.flatMap(descendants)];
  const readable={index:1,finish_reason:'stop',message:{content:'controlled saved reply'}};
  for(const subjectType of ['alert','incident','case'])for(const original of [
    {choices:[readable]}, {choices:[]}, {choices:{}}, {choices:[null]},
    {choices:[null,readable,{index:2,message:{content:{unexpected:'shape'}}}]}, null
  ]) {
    const receipt={raw:original,validation_error:original===null?'call_timeout':'model_choices_invalid'};
    const content=subjectType==='case'?{payload:receipt}:receipt;
    const data={artifact:{id:'controlled-artifact',[`${subjectType}_id`]:'controlled-subject',run_id:'controlled-run'},
      availability:'available',content_json:content};
    const raw=JSON.stringify(data,null,2),unchanged=JSON.stringify(data);
    const view=artifactContent(data,raw,'完整原件',{
      node,facts:rows=>Object.assign(node('dl'),{rows}),notice:text=>node('p',text),
      rawDetails:(record,title)=>Object.assign(node('details',title),{record}),
      download:(bytes,filename)=>Object.assign(node('button','下载完整 HTTP 响应'),{bytes,filename})
    });
    const visible=descendants(view),texts=visible.map(item=>item.textContent);
    assert.ok(visible.some(item=>item.textContent==='展开完整原件内容'&&item.record===content));
    assert.ok(visible.some(item=>item.textContent==='查看完整 HTTP 包装与元数据'&&item.record===data));
    const download=visible.find(item=>item.textContent==='下载完整 HTTP 响应');
    assert.equal(download.bytes,raw);
    assert.equal(download.filename,'controlled-artifact.json');
    const hasText=Array.isArray(original?.choices)&&original.choices.includes(readable);
    assert.equal(texts.includes(readable.message.content),hasText);
    assert.equal(texts.includes('已保存模型响应，但没有可直接显示的正文；请展开完整原件查看。'),original!==null&&!hasText);
    assert.ok(!visible.some(item=>item.tag==='pre'&&typeof item.textContent!=='string'));
    if(hasText)assert.ok(visible.some(item=>item.rows?.some(([key,value])=>key==='模型结束原因'&&value===readable.finish_reason)));
    assert.equal(JSON.stringify(data),unchanged);
  }
});
