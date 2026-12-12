import type { MetadataRoute } from "next";

type ShareManifest = MetadataRoute.Manifest & {
  share_target: {action: string; method: string; enctype: string; params: {files: {name: string; accept: string[]}[]}};
};

export default function manifest(): ShareManifest {
  return {
    id: "/",
    name: "Receiptor AI",
    short_name: "Receiptor",
    description: "Capture receipts and review source-linked spending.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#f7f9fc",
    theme_color: "#ffffff",
    icons: [
      {src: "/receiptor-192.png", sizes: "192x192", type: "image/png", purpose: "any"},
      {src: "/receiptor-512.png", sizes: "512x512", type: "image/png", purpose: "any"},
      {src: "/receiptor-512.png", sizes: "512x512", type: "image/png", purpose: "maskable"},
    ],
    share_target: {
      action: "/share/receipt", method: "POST", enctype: "multipart/form-data",
      params: {files: [{name: "receipt", accept: ["image/jpeg", "image/png", "application/pdf", ".jpg", ".jpeg", ".png", ".pdf"]}]},
    },
  };
}
