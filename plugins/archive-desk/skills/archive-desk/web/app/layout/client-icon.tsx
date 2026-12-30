import Image from "next/image";
import { useContext } from "react";
import { ClientIcons } from "@/providers";

/**
 * @function 展示来源品牌图标，自定义来源沿用机器人头像
 * @param source 归档客户端标识
 * @return 装饰性图标，名称由旁边的文字提供
 */
export function ClientIcon({ source }: { source: string }) {
  const icons = useContext(ClientIcons);
  const src = Object.hasOwn(icons, source) && icons[source];
  if (src)
    return (
      <Image
        className="client-icon"
        src={src}
        width={24}
        height={24}
        unoptimized
        alt=""
      />
    );
  return (
    <svg
      width={23}
      height={23}
      viewBox="0 0 24 24"
      fill="currentColor"
      aria-hidden
    >
      <path
        fillRule="evenodd"
        d="M8 6.5h5.3a5.8 5.8 0 0 0 5.2 4.2 7 7 0 0 1 .5 2.6v1.2A6.5 6.5 0 0 1 12.5 21H8a6.5 6.5 0 0 1-6.5-6.5V13A6.5 6.5 0 0 1 8 6.5Zm-.9 4.75a1.25 1.25 0 0 0-1.25 1.25V15a1.25 1.25 0 0 0 2.5 0v-2.5a1.25 1.25 0 0 0-1.25-1.25Zm6.3 0a1.25 1.25 0 0 0-1.25 1.25V15a1.25 1.25 0 0 0 2.5 0v-2.5a1.25 1.25 0 0 0-1.25-1.25Z"
      />
      <path d="M18.8 1.2c.6 2.4 1.3 3.1 3.7 3.7a.5.5 0 0 1 0 1c-2.4.6-3.1 1.3-3.7 3.7a.5.5 0 0 1-1 0c-.6-2.4-1.3-3.1-3.7-3.7a.5.5 0 0 1 0-1c2.4-.6 3.1-1.3 3.7-3.7a.5.5 0 0 1 1 0Z" />
    </svg>
  );
}
