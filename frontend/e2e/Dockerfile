# Playwright runner for the end-to-end suite (increment 7.5). Chromium and Firefox come with the
# image; Microsoft Edge for Linux is installed here as root (P13: on the WSL host it needs sudo).
FROM mcr.microsoft.com/playwright:v1.65.1-noble
WORKDIR /e2e
RUN npx -y playwright@1.65.1 install --with-deps msedge \
 && npm init -y >/dev/null \
 && npm install --save-exact @playwright/test@1.65.1 @axe-core/playwright@4.14.0
ENV CI=1
CMD ["npx", "playwright", "test"]
