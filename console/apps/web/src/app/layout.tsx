import './globals.css';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Agent Workbench · 办公与数据分析',
  description: '用自然语言制作办公文件、整理 PDF 和会议纪要、分析数据并生成可视化成果',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
