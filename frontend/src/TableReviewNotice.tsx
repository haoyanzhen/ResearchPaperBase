export type TableReview = { status: 'pending'; affected_asset_count: number; candidate_count: number };

export function TableReviewNotice({ review }: { review?: TableReview }) {
  if (!review) return null;
  return <p role="alert">表格结构待核验，本轮未发布：{review.affected_asset_count} 篇论文中的 {review.candidate_count} 处表格候选尚未确认结构或原文位置。处理原文和诊断已保留，核验通过后才能继续发布。</p>;
}
