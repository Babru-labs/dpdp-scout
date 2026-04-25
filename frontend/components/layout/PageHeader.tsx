type Props = {
  title: string;
  breadcrumb?: React.ReactNode;
  actions?: React.ReactNode;
};

export function PageHeader({ title, breadcrumb, actions }: Props) {
  return (
    <div className="flex min-h-[50px] shrink-0 items-center justify-between border-b border-border bg-card px-8 py-3">
      <div>
        {breadcrumb && (
          <p className="text-xs text-muted-foreground">{breadcrumb}</p>
        )}
        <h1 className="text-sm font-semibold text-foreground">{title}</h1>
      </div>
      {actions && (
        <div className="flex items-center gap-3">{actions}</div>
      )}
    </div>
  );
}
