import { useState, type CSSProperties } from "react"

import { cn } from "@/lib/utils"

interface IconWithInitialsProps {
  src: string | null | undefined
  alt: string
  // the first two letters stand in for an image that is missing or fails
  label: string
  className?: string
  imgClassName?: string
  textClassName?: string
}

const IMG_STYLE: CSSProperties = { WebkitUserSelect: "none" }

/**
 * An icon that shows the initials of `label` when there is no image or it
 * cannot be loaded, which happens to whole CDNs (e.g. Cloudflare addresses
 * blocked in some countries).
 */
export function IconWithInitials({
  src,
  alt,
  label,
  className,
  imgClassName = "object-contain",
  textClassName = "text-sm",
}: IconWithInitialsProps) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const showImage = Boolean(src) && src !== failedSrc

  return (
    <div className={cn("relative flex-shrink-0", className)}>
      {showImage ? (
        <img
          key={src}
          src={src!}
          alt={alt}
          className={cn(
            "h-full w-full pointer-events-none select-none",
            imgClassName,
          )}
          draggable={false}
          style={IMG_STYLE}
          onError={() => setFailedSrc(src!)}
        />
      ) : (
        <div className="absolute inset-0 flex items-center justify-center rounded-full bg-gray-300 dark:bg-gray-600">
          <span
            className={cn(
              "font-bold text-gray-700 dark:text-gray-300",
              textClassName,
            )}
          >
            {label.slice(0, 2).toUpperCase()}
          </span>
        </div>
      )}
    </div>
  )
}
