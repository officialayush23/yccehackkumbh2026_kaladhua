import { cn } from "cn"

function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      className={cn("ee-skeleton rounded-[10px]", className)}
      {...props}
    />
  )
}

export { Skeleton }
