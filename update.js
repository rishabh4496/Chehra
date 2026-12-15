module.exports = {
  run: [
    {
      method: "shell.run",
      params: {
        message: "git pull"
      }
    },
    {
      method: "shell.run",
      params: {
        path: "apps/desktop",
        bluefairy: "off",
        message: [
          "npm ci",
          "npm run build"
        ]
      }
    }
  ]
}
