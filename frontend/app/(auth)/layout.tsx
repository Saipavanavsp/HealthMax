import { Logo, SafetyNotice } from "@/components/brand";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <aside className="hidden flex-col justify-between bg-sidebar p-10 text-sidebar-fg lg:flex">
        <Logo className="text-white" />
        <blockquote className="max-w-md text-2xl leading-snug font-medium text-white">
          Your data, your care team, your decision. Every view of a patient record is permissioned and logged.
        </blockquote>
        <SafetyNotice className="max-w-md text-sidebar-fg/80" />
      </aside>
      <main className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-md">
          <Logo className="mb-10 lg:hidden" />
          {children}
        </div>
      </main>
    </div>
  );
}
