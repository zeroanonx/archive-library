"use client";
import { createContext } from "react";

/** @constant 静态构建时内嵌的客户端图标，按归档来源标识查找 */
export const ClientIcons = createContext<Record<string, string>>({});
