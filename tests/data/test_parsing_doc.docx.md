# This is an Example Text Header

This is an example opening sentence with not formatting

## Test case: Inline formatting

Here is **bold**, *italic*, ***bold italic***, ~~strikethrough~~. Here are some plain characters that could bother the parser: a\_b, 2\*3, \$5, \*\*Hello\*\*, \<a href=”example.com”>not a link, but looks like one\</a>

## Links

This [link](https://example.com/) goes to example.com and this [link](#headings) goes to the heading examples at the end of the doc.

## Lists

- Top level
    - Sub-level 1
    - Sub-level 1still
        - Sub-level 2
            - Sub-level 3
        - Back to sub-level 2
    - Back to sub-level 1
        - Down to sub-level 2 again

Some plain text that could appear between lists.

1. This the first item in a numbered list
2. This is the second item
    1. The is the sub-item in a numbered list
    2. This is the next sub-item
        1. This is the sub-sub-item
    3. Back to the next sub-item
3. This is the third item

## Equations

Inline equation: $E=m{c}^{2}$ and the next equation ${a}^{2}+{b}^{2}={c}^{2}$

$$x= \frac{-b\pm \sqrt{{b}^{2}-4ac}}{2a}$$

$$\sum_{i=1}^{n} {a}_{i}\leq \int_{0}^{\infty } f\left( x \right)dx$$

$$\left( \begin{matrix} 1 & 0 \\ 0 & 1 \end{matrix} \right)$$

## Tables

Table with merges

| Merged Header | Third Column |  |
| --- | --- | --- |
| Merged Rows Col 1 rows 2 and 3 | Col 2 row 2 has pipe inside \| | Col 3 row 2 |
|  | Col 2 row 3 | Col 3 row 3 |
| Col 1 row 4 | Col 2 row 4 | Col 3 row 4 |

Table with equation and sub table

| Equation: $a=\pi {r}^{2}$ | Col 1 row 1 \| Col 2 row 1 Col 1 row 2 \| Col 2 row2 |
| --- | --- |

## Images

This is an inline image ![image](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAKAAAAA8CAIAAABuCSZCAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAArklEQVR4nO3RQREAEBAAQJm87y2EEDIJIYQQQoggxj3szDbYciJS3FVTtNlTxNgpimDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggUL/j34AU7k8avjvzszAAAAAElFTkSuQmCC) with some text after.

The following image is on its own:

![image](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAKAAAAA8CAIAAABuCSZCAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAArklEQVR4nO3RQREAEBAAQJm87y2EEDIJIYQQQoggxj3szDbYciJS3FVTtNlTxNgpimDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggULFixYsGDBggUL/j34AU7k8avjvzszAAAAAElFTkSuQmCC)

## Headings

### Heading level 3

#### Heading level 4

##### Heading level 5
