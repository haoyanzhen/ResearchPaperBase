import { fireEvent, render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { ReviewProgress } from './ReviewProgress';

const chapters=[{id:'a',title:'观测'},{id:'b',title:'预测'}];
const active={task_id:'one',target:{type:'review_chapter',id:'a'},revision:'t1',attempt_id:'attempt',
  execution_status:'running',cancel_url:'/cancel',created_at:new Date(Date.now()-91000).toISOString()};
test('current outline only, reconfirmation and chapter navigation',()=>{
  const open=vi.fn();
  render(<ReviewProgress locked={false} tasks={[]} open={open} chapters={chapters} summaries={[
    {id:'a',revision:'r',confirmed_revision:'r'},
    {id:'b',revision:'r',confirmed_revision:'r',brief_reconfirmation_required:true},
    {id:'removed',revision:'r',confirmed_revision:'r'},
  ]}/>);
  expect(screen.getByText('章节已确认 1 / 2')).toBeVisible();
  fireEvent.click(screen.getByText('2 · 待重新确认'));
  expect(open).toHaveBeenCalledWith('b');
});
test('only a writer can explicitly cancel the current attempt',()=>{
  const props={tasks:[active],locked:false,chapters};
  const cancel=vi.fn();
  const view=render(<ReviewProgress {...props}/>);
  expect(screen.queryByText(/取消任务/)).toBeNull();
  expect(screen.getByText(/已等待 1 分/)).toBeVisible();
  view.rerender(<ReviewProgress {...props} cancel={cancel}/>);
  const prompt=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  fireEvent.click(screen.getByText(/取消任务/));
  expect(cancel).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText(/取消任务/));
  expect(cancel).toHaveBeenCalledWith(active);
  prompt.mockRestore();
});
test('successful retry retains failure history without an active alert',()=>{
  const failed={...active,execution_status:'failed',error:{code:'TIMEOUT'}};
  const view=render(<ReviewProgress locked={false} tasks={[failed]} chapters={chapters}/>);
  expect(screen.getByRole('alert')).toHaveTextContent('TIMEOUT');
  view.rerender(<ReviewProgress locked={false} tasks={[failed,{...active,task_id:'new',execution_status:'succeeded'}]} chapters={chapters}/>);
  expect(screen.queryByRole('alert')).toBeNull();
  fireEvent.click(screen.getByText(/失败与取消记录/));
  expect(screen.getByText(/TIMEOUT/)).toBeVisible();
});
test('a parallel chapter cannot clear an unrelated failure',()=>{
  const failed={...active,execution_status:'failed'};
  const parallel={...active,task_id:'two',target:{...active.target,id:'b'}};
  const view=render(<ReviewProgress locked={false} tasks={[failed,parallel]} chapters={chapters}/>);
  expect(screen.getByRole('alert')).toHaveTextContent('观测');
  view.rerender(<ReviewProgress locked={false} tasks={[failed,{...parallel,execution_status:'succeeded'}]} chapters={chapters}/>);
  expect(screen.getByRole('alert')).toHaveTextContent('观测');
});
