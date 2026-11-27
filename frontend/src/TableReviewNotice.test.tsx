import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { TableReviewNotice } from './TableReviewNotice';

describe('table structure publication gate', () => {
  it('shows pending verification, retained evidence and blocked publication', () => {
    render(<TableReviewNotice review={{ status: 'pending', affected_asset_count: 2, candidate_count: 3 }} />);
    const alert = screen.getByRole('alert');
    expect(alert.textContent).toContain('表格结构待核验，本轮未发布');
    expect(alert.textContent).toContain('2 篇论文中的 3 处表格候选');
    expect(alert.textContent).toContain('处理原文和诊断已保留');
  });
  it('does not certify table quality when no review record exists', () => {
    const { container } = render(<TableReviewNotice />);
    expect(container.textContent).toBe('');
  });
});
