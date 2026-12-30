const origin = process.env.DEVMATE_CLOUD_ORIGIN || "http://127.0.0.1:8100";

export default {
  async rewrites() {
    return ["backup", "profile"].map((resource) => ({
      source: `/cloud/${resource}`,
      destination: `${origin}/api/v1/${resource}`,
    }));
  },
};
