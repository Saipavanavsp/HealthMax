/** Page title in the light display face, with an optional lead paragraph and actions. */
export function PageHeader({ title, description, children }: { title: string; description?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4 sm:mb-8 print:mb-4">
      <div className="min-w-0">
        <h1 className="text-3xl font-medium tracking-tight sm:text-[2.5rem] sm:leading-[1.1]">{title}</h1>
        {description && <p className="mt-2 max-w-2xl text-muted">{description}</p>}
      </div>
      {children}
    </div>
  );
}
