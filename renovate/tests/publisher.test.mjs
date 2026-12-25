import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
const source = execFileSync('yq',['-r','.data."publish-audit.mjs"','renovate/scripts-configmap.yaml'])
const {trusted, green} = await import('data:text/javascript;base64,' + source.toString('base64'))
const actor = {id:41898282}
const webFlow = {id:19864447}
const signed = {author:actor, committer:webFlow,commit:{verification:{verified:true},message:'pnpm audit 3 to 0'},
  parents:[{sha:'base'}],files:[{filename:'pnpm-lock.yaml',status:'modified'}]}
const pr = {state:'open',draft:false,head:{sha:'current'},base:{sha:'base'},mergeable:true,mergeable_state:'clean'}
const audit = {name:'audit',head_sha:'current',app:{id:15368},conclusion:'success'}
const skippedOptional = {name:'Format and commit',head_sha:'current',app:{id:15368},conclusion:'skipped'}
function ok(runs,p={},status={total_count:0}) {
  return green({...pr,...p},'current','base',['audit'],{check_runs:runs,total_count:runs.length},status)
}
test('only a signed dependency change on the current base',()=>{
  assert(trusted(signed,'base'))
  assert(trusted({...signed,committer:actor},'base'))
  assert(!trusted(signed,'newer'))
  assert(!trusted({...signed,author:{id:1}},'base'))
  assert(!trusted({...signed,committer:{id:1}},'base'))
  assert(!trusted({...signed,files:[{filename:'index.js',status:'modified'}]},'base'))
  assert(!trusted({...signed,commit:{...signed.commit,verification:{verified:false}}},'base'))
})
test('requires the current Actions audit and all checks to succeed',()=>{
  assert(ok([audit]))
  assert(ok([audit,skippedOptional]))
  assert(!ok([]))
  for (const prop of [{name:'other'},{head_sha:'old'},{app:{id:1}},{conclusion:'skipped'}]) {
    assert(!ok([{...audit,...prop}]))
  }
  for (const conclusion of [null,'failure','cancelled']) assert(!ok([audit,{...audit,conclusion}]))
  assert(!ok([audit],{},{total_count:1,state:'failure'}))
})
test('stale heads, drafts and required reviews remain open',()=>{
  for (const prop of [{draft:true},{head:{sha:'other'}},{mergeable_state:'blocked'},{mergeable:false}]) {
    assert(!ok([audit],prop))
  }
})
