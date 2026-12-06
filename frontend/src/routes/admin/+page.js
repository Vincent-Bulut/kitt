import { instance } from "$lib/axiosAPI.js";

export async function load() {
  try {
    const response = await instance.get('/admin/portfolios');
    return { portfolios: response.data || [] };
  } catch (error) {
    console.error(error);
    // @ts-ignore
    return { portfolios: [], error: error.message };
  }
}
