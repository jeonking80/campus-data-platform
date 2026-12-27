# 화면의 컨테이너 이미지. 만들기: docker build -t campus-web web
FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN STANDALONE=1 NEXT_TELEMETRY_DISABLED=1 npm run build

FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /app
# 파일의 주인은 root로 두어 실행하는 계정이 코드를 바꿀 수 없게 한다
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
USER node
# 클라우드에서 /tmp를 일반 계정이 쓸 수 있게 한다. 이 줄이 없으면 Fargate가 관리자만 쓸 수 있는 폴더를 붙인다
VOLUME /tmp
EXPOSE 3000
CMD ["node", "server.js"]
