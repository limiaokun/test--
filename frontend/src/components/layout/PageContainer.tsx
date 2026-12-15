export function PageContainer({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-[1440px] px-4 pb-28 pt-5 sm:px-6 sm:pb-10 sm:pt-6 lg:px-8">
      {children}
    </div>
  )
}
