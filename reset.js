module.exports = {
  run: [
    {
      method: "fs.rm",
      params: {
        path: ".venv"
      }
    },
    {
      method: "fs.rm",
      params: {
        path: "apps/desktop/dist"
      }
    }
  ]
}
