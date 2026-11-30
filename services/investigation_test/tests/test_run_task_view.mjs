// Controlled saved-task responses only; no business writes or model calls.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readRunTask, readPart, checkTaskIdentity} from '../web/viewer_state.mjs';
import {executionFlow, matchingAttempt} from '../web/execution_flow.mjs';
import {localEndLabel} from '../web/delivery_view.mjs';

const savedTask = mapping => ({...mapping, task_id:'task', source:'user', status:'completed',
  latest_run_id:'later-run', request:{}, attempts:[
    {run_id:'earlier-run',attempt_no:1,outcome:'unknown',local_state:'ended',error_code:'call_timeout',error_stage:'model'},
    {run_id:'later-run',attempt_no:2,outcome:'completed',local_state:'ended',error_code:null,error_stage:null},
  ]});

test('all three subject types read the selected historical attempt and display its own failure', async()=>{
  const previousWindow=globalThis.window;
  globalThis.window={matchMedia:()=>({matches:false})};
  try {
    for(const subject_type of ['alert','incident','case']) {
      const mapping={subject_type,subject_id:'subject',task_id:'task'};
      const task=savedTask(mapping), requested=[];
      const actual=await readRunTask({mapping,runId:'earlier-run',
        readTask:async id=>{requested.push(id);return task;},
        readTasks:async()=>{assert.fail('An explicit task must not require a directory scan');}});
      assert.deepEqual(requested,['task']);
      assert.equal(matchingAttempt(actual,'earlier-run').error_code,'call_timeout');
      assert.equal(localEndLabel({id:'earlier-run',state:'unknown'},actual,null),'本地执行已结束，远端结果未知');
      const buttons=[],rows=[];
      const node=(tag,textContent=null)=>({tag,textContent,children:[],dataset:{},
        append(...children){this.children.push(...children);},
        replaceChildren(...children){this.children=children;},setAttribute(){}});
      executionFlow({run:{id:'earlier-run',state:'unknown'},steps:[],artifacts:[],result:null,
        context:{task:actual},current:()=>true,onInspect:()=>{},
        ui:{node,button:(text,click)=>{const b=node('button',text);b.click=click;buttons.push(b);return b;},
          facts:values=>{rows.push(...values);return node('dl');},rawDetails:()=>node('details'),
          notice:text=>node('p',text),resultCard:()=>node('div'),contentCard:()=>node('div')}});
      const taskButton=buttons.find(b=>b.children.some(child=>child.textContent==='任务受理与执行'));
      assert.equal(taskButton.className,'flow-node state-unknown');
      assert.ok(taskButton.children.some(child=>child.tag==='small'&&child.textContent==='结果待确认'));
      await taskButton.click();
      assert.ok(rows.some(([name,value])=>name==='本轮尝试'&&value===1));
      assert.ok(rows.some(([name,value])=>name==='本轮尝试结果'&&value==='结果待确认'));
      assert.ok(rows.some(([name,value])=>name==='本轮错误代码'&&value==='call_timeout'));
      assert.ok(rows.some(([name,value])=>name==='本轮错误环节'&&value==='model'));
      assert.ok(rows.some(([name,value])=>name==='任务当前状态'&&value==='已完成'));
    }
  } finally {
    if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;
  }
});

test('entry without a task ID uses actual attempts and does not guess missing or ambiguous relations',async()=>{
  const mapping={subject_type:'case',subject_id:'subject'},task=savedTask(mapping);
  const read=tasks=>readRunTask({mapping,runId:'earlier-run',readTasks:async()=>tasks,
    readTask:async()=>assert.fail('Directory details already contain the actual attempts')});
  assert.equal(await read([task]),task);
  assert.equal(await read([{...task,attempts:[],latest_run_id:'earlier-run'}]),null);
  await assert.rejects(read([task,{...task,task_id:'shared-task'}]),/多个任务/);
});

test('explicit task errors stay local without substituting another task or Run',async()=>{
  const mapping={subject_type:'incident',subject_id:'subject',task_id:'task'};
  const task=savedTask(mapping),readTasks=async()=>assert.fail('No fallback for explicit association');
  for(const value of [{...task,task_id:'different'}, {...task,subject_type:'case'},
    {...task,subject_id:'different'}, {...task,attempts:[]}]) {
    const part=await readPart(()=>readRunTask({mapping,runId:'earlier-run',readTask:async()=>value,readTasks}));
    assert.equal(part.availability,'error');assert.equal(part.data,null);
  }
  const part=await readPart(()=>readRunTask({mapping,runId:'earlier-run',
    readTask:async()=>{throw new Error('HTTP 404');},readTasks}));
  assert.equal(part.error,'HTTP 404');
  assert.throws(()=>checkTaskIdentity(mapping,{...task,subject_id:'different'}),/身份/);
});

test('opening a task attempt refreshes that task instead of retaining its old state',async()=>{
  const mapping={subject_type:'alert',subject_id:'subject'},task=savedTask(mapping),requested=[];
  const value=await readRunTask({mapping,runId:'earlier-run',task:{...task,status:'running'},
    readTask:async id=>{requested.push(id);return task;},readTasks:async()=>assert.fail('No directory scan')});
  assert.deepEqual(requested,['task']);assert.equal(value.status,'completed');
});
