import { expect, test, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { ResearchInputClassification } from './ResearchInputClassification';

test('old classification write must not notify a new session after unmount', async () => {
 let reject!: (reason: unknown) => void;
 const failed=vi.fn();
 const write=vi.fn(() => new Promise((_,r)=>{reject=r;}));
 const api=vi.fn(async()=>({revision:'r1',source:{content_revision:'c1'},classification:'private',confirmation_status:'unconfirmed'}));
 const view=render(<ResearchInputClassification project="p" source="q" actor="a" disabled={false} api={api as never} write={write as never} failed={failed}/>);
 await waitFor(()=>expect(screen.getByRole('button',{name:'确认问题分类',hidden:true})).toBeInTheDocument());
 fireEvent.click(screen.getByText(/历史问题资料分类/));
 await waitFor(()=>expect(screen.getByLabelText('问题分类')).toHaveValue('private'));
 fireEvent.change(screen.getByLabelText('分类依据'),{target:{value:'this is private input'}});
 fireEvent.submit(screen.getByRole('button',{name:'确认问题分类'}).closest('form')!);
 expect(write).toHaveBeenCalledOnce();
 view.unmount();
 await act(async()=>{reject(Object.assign(new Error('old request denied'),{code:'PERMISSION_RESOURCE_UNAVAILABLE'}));});
 expect(failed).not.toHaveBeenCalled();
});
