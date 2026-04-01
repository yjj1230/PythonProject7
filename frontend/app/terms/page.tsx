import Link from 'next/link';

export default function TermsPage() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto max-w-3xl px-6 py-16">
        <h1 className="text-3xl font-bold">服务条款</h1>
        <p className="mt-4 text-muted-foreground">
          当前页面为占位版本，可用于避免登录页跳转到不存在的路由。
        </p>
        <p className="mt-3 text-muted-foreground">
          如需正式内容，可以后续补充平台使用规则、账号责任、免责声明与服务变更说明。
        </p>
        <Link href="/login" className="mt-8 inline-block text-primary hover:underline">
          返回登录
        </Link>
      </div>
    </main>
  );
}
